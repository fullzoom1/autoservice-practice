"""Flask UI for autoservice: orders, search, analytics, exports and audit."""
import csv
import io
import os
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from flask import Flask, flash, redirect, render_template, request, url_for, Response, session, g, abort

import config
from modules import directories, orders, dispatcher, estimate, search, analytics, audit
from modules.db import Storage
from modules.errors import AppError
from modules.models import need_text, CATEGORIES, STATUSES
from modules import accounts, notifications, import_export, backups, order_archive


def create_app(storage=None):
    app = Flask(__name__)
    app.secret_key = os.environ.get("FLASK_SECRET_KEY", "local-development-key")

    @app.template_filter("local_datetime")
    def local_datetime(value):
        """Render stored UTC timestamps in Stockholm local time."""
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=ZoneInfo("UTC"))
            return parsed.astimezone(ZoneInfo("Europe/Stockholm")).strftime("%d.%m.%Y %H:%M:%S")
        except (TypeError, ValueError, ZoneInfoNotFoundError):
            # Keep the journal available even if the host lacks IANA timezone data.
            return str(value or "")
    if storage is None:
        storage = Storage.load(config.DATA_FILE) if os.path.exists(config.DATA_FILE) else Storage()
    app.config["STORAGE"] = storage
    auth_path = os.environ.get("AUTOSERVICE_AUTH_DB", "data/accounts.sqlite3")
    accounts.ensure_admin(auth_path)
    app.config["AUTH_DB"] = auth_path

    def db():
        return app.config["STORAGE"]

    def persist():
        db().save(config.DATA_FILE)

    def current_user():
        return getattr(g, "current_user", None)

    def record_audit(*args, **kwargs):
        actor = current_user()
        kwargs.setdefault("user", actor["username"] if actor else "system")
        event = audit.record(db(), *args, **kwargs)
        if actor:
            event["user_id"] = actor["id"]
        return event

    def scoped_orders():
        actor = current_user()
        items = [item for item in search.search_orders(db(), **order_filters()) if not getattr(item, "is_archived", False)]
        if actor and actor["role"] == "client":
            return [item for item in items if item.client_id == actor["linked_id"]]
        if actor and actor["role"] == "master":
            return [item for item in items if item.master_id == actor["linked_id"]]
        return items

    def order_filters():
        allowed = ("q", "status", "category", "master_id", "client_id",
                   "date_from", "date_to", "min_total", "max_total", "sort_by", "direction")
        return {key: request.args.get(key, ("id" if key == "sort_by" else "asc" if key == "direction" else "")) for key in allowed}

    def filtered_orders():
        try:
            return scoped_orders()
        except AppError as exc:
            flash(str(exc), "error")
            return []

    @app.get("/")
    def index():
        return redirect(url_for("orders_view"))

    @app.get("/orders")
    def orders_view():
        items = filtered_orders()
        actor = current_user()
        if actor and actor["role"] == "client":
            items = [item for item in items if item.client_id == actor["linked_id"]]
        elif actor and actor["role"] == "master":
            items = [item for item in items if item.master_id == actor["linked_id"]]
        all_clients = directories.list_clients(db())
        all_cars = directories.list_cars(db())
        all_masters = list(db().masters.values())
        if actor and actor["role"] == "client":
            all_clients = [c for c in all_clients if c.id == actor["linked_id"]]
            all_cars = [c for c in all_cars if c.client_id == actor["linked_id"]]
            all_masters = []
        elif actor and actor["role"] == "master":
            all_clients = []
            all_cars = []
            all_masters = [m for m in all_masters if m.id == actor["linked_id"]]
        return render_template(
            "orders_list.html", orders=items, clients=all_clients,
            cars=all_cars, services=db().services.values(),
            client_map=db().clients, car_map=db().cars, masters=all_masters,
            statuses=STATUSES, categories=CATEGORIES, filters=order_filters(),
            estimate=estimate.get_estimate,
        )

    @app.get("/orders/export.csv")
    def export_orders():
        items = filtered_orders()
        output = io.StringIO()
        writer = csv.writer(output, delimiter=";")
        writer.writerow(["Номер заявки", "Дата создания", "Клиент", "Телефон", "Автомобиль",
                         "Категория", "Описание", "Статус", "Мастер", "Услуги",
                         "Нормо-часы", "Работы, руб.", "Запчасти, руб.", "Итого, руб."])
        for order in items:
            client = db().clients.get(order.client_id)
            car = db().cars.get(order.car_id)
            master = db().masters.get(order.master_id) if order.master_id else None
            writer.writerow([
                order.id, getattr(order, "created_at", ""),
                client.full_name if client else "", client.phone if client else "",
                car.plate if car else "", order.category, order.problem, order.status,
                master.full_name if master else "",
                ", ".join(line.name for line in order.services), order.hours(),
                str(order.work_total), str(order.parts_total), str(order.total),
            ])
        return Response("\ufeff" + output.getvalue(), content_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": "attachment; filename=autoservice_orders.csv"})

    @app.get("/analytics")
    def analytics_view():
        date_from = request.args.get("date_from", "")
        date_to = request.args.get("date_to", "")
        try:
            report = analytics.build_report(db(), date_from, date_to)
        except ValueError:
            flash("Некорректный период отчёта.", "error")
            date_from, date_to = "", ""
            report = analytics.build_report(db())
        return render_template("analytics.html", report=report)

    @app.get("/analytics/export.csv")
    def export_analytics():
        date_from = request.args.get("date_from", "")
        date_to = request.args.get("date_to", "")
        try:
            report = analytics.build_report(db(), date_from, date_to)
        except ValueError:
            flash("Некорректный период отчёта.", "error")
            return redirect(url_for("analytics_view"))
        output = io.StringIO()
        writer = csv.writer(output, delimiter=";")
        writer.writerow(["Показатель", "Значение"])
        for label, value in [
            ("Начало периода", report["period_from"] or "Все даты"),
            ("Конец периода", report["period_to"] or "Все даты"),
            ("Всего заявок", report["total_orders"]),
            ("Выдано заявок", report["issued_orders"]),
            ("Активных заявок", report["active_orders"]),
            ("Отменено заявок", report["cancelled_orders"]),
            ("Выручка, руб.", report["revenue"]),
            ("Средний чек, руб.", report["average_check"]),
            ("Трудоёмкость, ч", report["work_hours"]),
            ("Стоимость складских остатков, руб.", report["stock_value"]),
        ]:
            writer.writerow([label, value])
        writer.writerow([])
        writer.writerow(["Категория", "Количество заявок", "Выручка, руб.", "Часы"])
        for row in report["categories"]:
            writer.writerow([row["name"], row["orders"], row["revenue"], row["hours"]])
        writer.writerow([])
        writer.writerow(["Статус", "Количество заявок"])
        for row in report["statuses"]:
            writer.writerow([row["name"], row["count"]])
        writer.writerow([])
        writer.writerow(["Популярные услуги", "Количество", "Часы", "Выручка, руб."])
        for row in report["popular_services"]:
            writer.writerow([row["name"], row["count"], row["hours"], row["revenue"]])
        writer.writerow([])
        writer.writerow(["Мастер", "Активные заявки", "Загрузка, ч", "Лимит, ч"])
        for row in report["masters"]:
            writer.writerow([row["name"], row["orders"], row["hours"], row["limit"]])
        return Response("\ufeff" + output.getvalue(), content_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": "attachment; filename=autoservice_analytics.csv"})


    @app.route("/admin/import", methods=["GET", "POST"])
    def data_import():
        if current_user()["role"] != "admin": abort(403)
        staging = os.path.join(app.instance_path, "import-staging")
        os.makedirs(staging, exist_ok=True)
        if request.method == "POST" and request.form.get("confirm") == "1":
            token = session.pop("import_token", None)
            if not token or not token.isalnum():
                flash("Предпросмотр истёк. Загрузите файл заново.", "error")
                return redirect(url_for("data_import"))
            path = os.path.join(staging, token + ".upload")
            try:
                with open(path, "rb") as source:
                    raw = source.read()
                filename_path = os.path.join(staging, token + ".name")
                with open(filename_path, encoding="utf-8") as source:
                    filename = source.read()
                # Проверяем ещё раз по актуальному состоянию хранилища непосредственно перед записью.
                fresh = import_export.preview_import(db(), filename, raw)
                count = import_export.apply_import(db(), fresh)
                record_audit("bulk_import", fresh["entity"], result="success",
                             after={"created": count, "rejected": len(fresh["errors"])})
                persist()
                flash(f"Импорт подтверждён: добавлено {count}, отклонено {len(fresh['errors'])}.", "success")
            except Exception as exc:
                flash(f"Импорт не выполнен: {exc}", "error")
            finally:
                for suffix in (".upload", ".name"):
                    try: os.remove(os.path.join(staging, token + suffix))
                    except OSError: pass
            return redirect(url_for("data_import"))
        if request.method == "POST":
            upload = request.files.get("file")
            if not upload or not upload.filename:
                flash("Выберите файл.", "error")
            else:
                try:
                    raw = upload.read()
                    preview = import_export.preview_import(db(), upload.filename, raw)
                    token = uuid.uuid4().hex
                    with open(os.path.join(staging, token + ".upload"), "wb") as target:
                        target.write(raw)
                    with open(os.path.join(staging, token + ".name"), "w", encoding="utf-8") as target:
                        target.write(os.path.basename(upload.filename))
                    session["import_token"] = token
                    return render_template("data_import.html", preview=preview)
                except Exception as exc:
                    flash(str(exc), "error")
        return render_template("data_import.html", preview=None)

    @app.route("/admin/backups", methods=["GET", "POST"])
    def backup_manager():
        if current_user()["role"] != "admin": abort(403)
        folder=os.environ.get("AUTOSERVICE_BACKUP_DIR","backups")
        if request.method=="POST":
            name=request.form.get("name","")
            try:
                if name:
                    path=os.path.abspath(os.path.join(folder,name))
                    if os.path.dirname(path)!=os.path.abspath(folder): raise ValueError("Недопустимое имя файла.")
                    db_new=backups.restore_backup(path,folder,db())
                    backups.validate_user_links(db_new, app.config["AUTH_DB"])
                    app.config["STORAGE"]=db_new
                    persist()
                    record_audit("backup_restore","backup",details=name)
                    flash("Данные восстановлены. Предварительная копия текущего состояния создана.","success")
                else:
                    name=backups.create_backup(db(),folder)
                    record_audit("backup_create","backup",details=name)
                    flash("Резервная копия создана.","success")
                persist()
            except Exception as exc: flash(f"Операция не выполнена: {exc}","error")
            return redirect(url_for("backup_manager"))
        items=[]
        for name in backups.list_backups(folder):
            path=os.path.join(folder,name)
            try: backups.validate_backup(path); valid=True
            except Exception: valid=False
            items.append({"name":name,"valid":valid,"modified":datetime.fromtimestamp(os.path.getmtime(path)).strftime("%d.%m.%Y %H:%M")})
        return render_template("backups.html",items=items)

    @app.get("/orders/archive")
    def archived_orders_view():
        if current_user()["role"] != "admin": abort(403)
        items = order_archive.list_archived_orders(
            db(), status=request.args.get("status") or None,
            query=request.args.get("q") or None)
        return render_template("orders_archive.html", orders=items, statuses=STATUSES,
                               client_map=db().clients, car_map=db().cars, masters=db().masters)

    @app.post("/orders/<int:order_id>/archive")
    def archive_order_view(order_id):
        if current_user()["role"] != "admin": abort(403)
        try:
            with db().transaction():
                order = order_archive.archive_order(db(), order_id)
            record_audit("archive", "order", order_id,
                         after={"status": order.status, "archived_at": order.archived_at})
            persist()
            flash(f"Заявка №{order_id} перемещена в архив.", "success")
        except AppError as exc:
            record_audit("archive", "order", order_id, result="error", details=str(exc))
            persist()
            flash(str(exc), "error")
        return redirect(url_for("orders_view"))

    @app.post("/orders/<int:order_id>/restore")
    def restore_order_view(order_id):
        if current_user()["role"] != "admin": abort(403)
        try:
            with db().transaction():
                order = order_archive.restore_order(db(), order_id)
            record_audit("restore", "order", order_id,
                         after={"status": order.status, "is_archived": False})
            persist()
            flash(f"Заявка №{order_id} восстановлена.", "success")
        except AppError as exc:
            record_audit("restore", "order", order_id, result="error", details=str(exc))
            persist()
            flash(str(exc), "error")
        return redirect(url_for("archived_orders_view"))

    @app.post("/orders/bulk")
    def bulk_orders():
        if current_user()["role"] != "admin": abort(403)
        try:
            ids = sorted({int(x) for x in request.form.getlist("order_ids")})
            if not ids: raise ValueError("Выберите хотя бы одну заявку.")
            operation = request.form.get("operation")
            value = request.form.get("value", "")
            succeeded, failed = [], []
            for oid in ids:
                try:
                    with db().transaction():
                        order = orders.get_order(db(), oid)
                        before = {"status": order.status, "master_id": order.master_id}
                        if operation == "status":
                            orders.change_status(db(), oid, value)
                        elif operation == "assign":
                            dispatcher.assign_specific_master(db(), oid, int(value))
                        else:
                            raise ValueError("Неизвестная массовая операция.")
                        after = {"status": order.status, "master_id": order.master_id}
                    succeeded.append(oid)
                    record_audit("bulk_" + operation, "order", oid, before=before, after=after)
                except Exception as exc:
                    failed.append({"id": oid, "reason": str(exc)})
            persist()
            summary = "; ".join(f"№{x['id']}: {x['reason']}" for x in failed)
            flash(f"Массовая операция: успешно {len(succeeded)}, отклонено {len(failed)}." +
                  ((" " + summary) if summary else ""),
                  "success" if not failed else "error")
        except Exception as exc:
            flash(str(exc), "error")
        return redirect(url_for("orders_view"))

    @app.get("/audit")
    def audit_view():
        events = audit.list_events(
            db(), action=request.args.get("action") or None,
            entity=request.args.get("entity") or None,
            result=request.args.get("result") or None,
            query=request.args.get("q") or None,
        )
        return render_template("audit.html", events=events)

    @app.post("/clients")
    def create_client():
        try:
            client = directories.add_client(db(), request.form.get("full_name", ""), request.form.get("phone", ""))
            record_audit( "create", "client", client.id, after={"full_name": client.full_name, "phone": client.phone})
            persist()
            flash(f"Клиент «{client.full_name}» создан.", "success")
        except AppError as exc:
            record_audit( "create", "client", result="error", details=str(exc))
            persist()
            flash(str(exc), "error")
        return redirect(url_for("orders_view"))

    @app.post("/cars")
    def create_car():
        try:
            car = directories.add_car(db(), int(request.form["client_id"]), request.form.get("brand", ""),
                                      request.form.get("model", ""), request.form.get("plate", ""))
            record_audit( "create", "car", car.id, after={"plate": car.plate, "client_id": car.client_id})
            persist()
            flash(f"Автомобиль {car.plate} добавлен.", "success")
        except (AppError, ValueError, KeyError) as exc:
            record_audit( "create", "car", result="error", details=str(exc))
            persist()
            flash(str(exc) or "Проверьте данные автомобиля.", "error")
        return redirect(url_for("orders_view"))

    @app.post("/orders")
    def create_order_view():
        try:
            actor = current_user()
            requested_client_id = actor["linked_id"] if actor["role"] == "client" else int(request.form["client_id"])
            requested_car_id = int(request.form["car_id"])
            if actor["role"] == "client" and (requested_car_id not in db().cars or db().cars[requested_car_id].client_id != requested_client_id):
                raise AppError("Нельзя создать заявку на автомобиль другого клиента.")
            # Заявка и выбранная услуга создаются как одна операция.
            # Если услуга не существует или её добавление не удалось, откатываем
            # также саму заявку и счётчик идентификаторов.
            with db().transaction():
                order = orders.create_order(db(), requested_client_id, requested_car_id,
                                            request.form.get("category", ""), request.form.get("problem", ""))
                service_id = request.form.get("service_id")
                if service_id:
                    orders.add_service(db(), order.id, int(service_id))
            record_audit( "create", "order", order.id,
                         after={"status": order.status, "category": order.category, "problem": order.problem})
            notifications.notify_role(app.config["AUTH_DB"], "admin", "order_created",
                                      "Новая заявка", f"Создана заявка №{order.id}.", "order", order.id)
            persist()
            flash(f"Заявка №{order.id} создана.", "success")
        except (AppError, ValueError, KeyError) as exc:
            record_audit( "create", "order", result="error", details=str(exc))
            persist()
            flash(str(exc) or "Проверьте данные заявки.", "error")
        return redirect(url_for("orders_view"))

    @app.post("/orders/<int:order_id>/edit")
    def edit_order(order_id):
        try:
            order = orders.get_order(db(), order_id)
            before = {"problem": order.problem}
            if not order.is_editable():
                raise AppError("Редактировать можно только новую заявку.")
            order.problem = need_text(request.form.get("problem", ""), "описание проблемы")
            record_audit( "update", "order", order_id, before=before, after={"problem": order.problem})
            persist()
            flash(f"Заявка №{order_id} обновлена.", "success")
        except AppError as exc:
            record_audit( "update", "order", order_id, result="error", details=str(exc))
            persist()
            flash(str(exc), "error")
        return redirect(url_for("orders_view"))

    @app.post("/orders/<int:order_id>/assign")
    def assign_order(order_id):
        try:
            order = orders.get_order(db(), order_id)
            before = {"status": order.status, "master_id": order.master_id}
            master = orders.send_to_approval(db(), order_id)
            record_audit( "assign_master", "order", order_id, before=before,
                         after={"status": order.status, "master_id": order.master_id})
            notifications.notify_role(app.config["AUTH_DB"], "master", "order_assigned",
                                      "Назначена заявка", f"Вам назначена заявка №{order_id}.", "order", order_id,
                                      linked_id=master.id)
            notifications.notify_role(app.config["AUTH_DB"], "client", "order_status",
                                      "Изменение заявки", f"Для вашей заявки №{order_id} назначен мастер.",
                                      "order", order_id, linked_id=order.client_id)
            persist()
            flash(f"Назначен мастер: {master.full_name}.", "success")
        except AppError as exc:
            record_audit( "assign_master", "order", order_id, result="error", details=str(exc))
            persist()
            flash(str(exc), "error")
        return redirect(url_for("orders_view"))

    @app.post("/orders/<int:order_id>/start")
    def start_order(order_id):
        try:
            order = orders.get_order(db(), order_id)
            before = {"status": order.status}
            orders.start_work(db(), order_id)
            notifications.notify_role(app.config["AUTH_DB"], "client", "order_status",
                                      "Работы начаты", f"По заявке №{order_id} начались работы.",
                                      "order", order_id, linked_id=order.client_id)
            record_audit( "start_work", "order", order_id, before=before, after={"status": order.status})
            persist()
            flash("Работы начаты, запчасти списаны со склада.", "success")
        except AppError as exc:
            record_audit( "start_work", "order", order_id, result="error", details=str(exc))
            persist()
            flash(str(exc), "error")
        return redirect(url_for("orders_view"))

    @app.post("/orders/<int:order_id>/status")
    def change_order_status(order_id):
        # Завершать обслуживание и выдавать автомобиль может администратор.
        if current_user()["role"] != "admin":
            abort(403)
        new_status = request.form.get("status", "")
        try:
            order = orders.get_order(db(), order_id)
            before = {"status": order.status}
            orders.change_status(db(), order_id, new_status)
            event_type = "order_ready" if new_status == "Готова" else "order_issued"
            title = "Автомобиль готов" if new_status == "Готова" else "Заявка выдана"
            notifications.notify_role(
                app.config["AUTH_DB"], "client", event_type, title,
                f"Статус вашей заявки №{order_id}: {new_status.lower()}.",
                "order", order_id, linked_id=order.client_id)
            record_audit("change_status", "order", order_id, before=before,
                         after={"status": order.status})
            persist()
            flash(f"Статус заявки №{order_id}: {new_status.lower()}.", "success")
        except AppError as exc:
            record_audit("change_status", "order", order_id, result="error", details=str(exc))
            persist()
            flash(str(exc), "error")
        return redirect(url_for("orders_view"))

    @app.post("/orders/<int:order_id>/cancel")
    def cancel_order_view(order_id):
        try:
            order = orders.get_order(db(), order_id)
            before = {"status": order.status, "parts_written_off": order.parts_written_off}
            orders.cancel_order(db(), order_id)
            notifications.notify_role(app.config["AUTH_DB"], "client", "order_cancelled",
                                      "Заявка отменена", f"Заявка №{order_id} отменена.",
                                      "order", order_id, linked_id=order.client_id)
            record_audit( "cancel", "order", order_id, before=before,
                         after={"status": order.status, "parts_written_off": order.parts_written_off})
            persist()
            flash("Заявка отменена. Списанные детали автоматически не возвращались.", "success")
        except AppError as exc:
            record_audit( "cancel", "order", order_id, result="error", details=str(exc))
            persist()
            flash(str(exc), "error")
        return redirect(url_for("orders_view"))

    @app.get("/masters")
    def masters_view():
        report = dispatcher.master_report(db())
        actor = current_user()
        if actor and actor["role"] == "master":
            report = [item for item in report if item["id"] == actor["linked_id"]]
        query = request.args.get("q", "").strip().casefold()
        skill = request.args.get("skill", "").strip()
        if query:
            report = [item for item in report if query in item["name"].casefold()
                      or any(query in value.casefold() for value in item["skills"])]
        if skill:
            report = [item for item in report if skill in item["skills"]]
        skills = sorted({value for item in dispatcher.master_report(db()) for value in item["skills"]})
        return render_template("masters.html", masters=report, query=request.args.get("q", ""),
                               selected_skill=skill, skills=skills)


    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            user = accounts.authenticate(app.config["AUTH_DB"], request.form.get("username"),
                                         request.form.get("password"))
            if not user:
                flash("Неверный логин или пароль. Возможно, учётная запись заблокирована.", "error")
            else:
                session.clear()
                session["user_id"] = user["id"]
                login_event = record_audit("login", "user", user["id"], user=user["username"])
                login_event["user_id"] = user["id"]
                persist()
                target = request.args.get("next", "")
                if not target.startswith("/") or target.startswith("//"):
                    target = url_for("orders_view")
                return redirect(target)
        return render_template("login.html")

    @app.post("/logout")
    def logout():
        actor = current_user()
        if actor:
            record_audit("logout", "user", actor["id"], user=actor["username"])
            persist()
        session.clear()
        flash("Вы вышли из учётной записи.", "success")
        return redirect(url_for("login"))

    @app.route("/profile", methods=["GET", "POST"])
    def profile():
        actor = current_user()
        if request.method == "POST":
            try:
                updated = accounts.update_profile(app.config["AUTH_DB"], actor["id"],
                                                  request.form.get("display_name"), request.form.get("username"))
                record_audit("profile_update", "user", actor["id"], after={"username": updated["username"]})
                persist()
                flash("Профиль обновлён.", "success")
                return redirect(url_for("profile"))
            except ValueError as exc:
                flash(str(exc), "error")
        return render_template("profile.html", user=accounts.get_user(app.config["AUTH_DB"], actor["id"]))

    @app.post("/profile/password")
    def profile_password():
        try:
            accounts.change_password(app.config["AUTH_DB"], current_user()["id"],
                                     request.form.get("old_password"), request.form.get("new_password"))
            record_audit("password_change", "user", current_user()["id"])
            persist()
            flash("Пароль успешно изменён.", "success")
        except ValueError as exc:
            flash(str(exc), "error")
        return redirect(url_for("profile"))

    @app.get("/notifications")
    def notifications_view():
        items = notifications.list_for_user(app.config["AUTH_DB"], current_user()["id"])
        return render_template("notifications.html", items=items)

    @app.post("/notifications/read-all")
    def notifications_read_all():
        notifications.mark_all_read(app.config["AUTH_DB"], current_user()["id"])
        flash("Все уведомления отмечены как прочитанные.", "success")
        return redirect(url_for("notifications_view"))

    @app.post("/notifications/<int:notification_id>/read")
    def notification_read(notification_id):
        notifications.mark_read(app.config["AUTH_DB"], current_user()["id"], notification_id)
        return redirect(url_for("notifications_view"))

    @app.route("/admin/users", methods=["GET", "POST"])
    def admin_users():
        auth_db = app.config["AUTH_DB"]
        if request.method == "POST":
            try:
                role = request.form.get("role")
                linked_id = request.form.get("linked_id") or None
                linked_id = int(linked_id) if linked_id else None
                if role == "client" and (linked_id is None or linked_id not in db().clients):
                    raise ValueError("Для роли клиента выберите существующего клиента.")
                if role == "master" and (linked_id is None or linked_id not in db().masters):
                    raise ValueError("Для роли мастера выберите существующего мастера.")
                user = accounts.create_user(auth_db, request.form.get("username"), request.form.get("password"),
                                            request.form.get("display_name"), role, linked_id)
                record_audit("user_create", "user", user["id"], after={"username": user["username"], "role": role})
                persist()
                flash(f"Учётная запись {user['username']} создана.", "success")
            except (ValueError, TypeError) as exc:
                flash(str(exc), "error")
        users = accounts.list_users(auth_db, request.args.get("q", ""))
        stats = accounts.user_stats(auth_db)
        return render_template("admin_users.html", users=users, stats=stats, roles=accounts.ROLES,
                               masters=list(db().masters.values()), clients=list(db().clients.values()),
                               query=request.args.get("q", ""))

    @app.post("/admin/users/<int:user_id>/role")
    def admin_user_role(user_id):
        try:
            role = request.form.get("role")
            linked_id = request.form.get("linked_id") or None
            linked_value = int(linked_id) if linked_id else None
            if role == "client" and (linked_value is None or linked_value not in db().clients):
                raise ValueError("Для роли клиента выберите существующего клиента.")
            if role == "master" and (linked_value is None or linked_value not in db().masters):
                raise ValueError("Для роли мастера выберите существующего мастера.")
            accounts.update_role(app.config["AUTH_DB"], user_id, role, linked_value)
            record_audit("user_role_change", "user", user_id, after={"role": role})
            persist()
            flash("Роль пользователя обновлена.", "success")
        except (ValueError, TypeError) as exc:
            flash(str(exc), "error")
        return redirect(url_for("admin_users"))

    @app.post("/admin/users/<int:user_id>/block")
    def admin_user_block(user_id):
        try:
            blocked = request.form.get("blocked") == "1"
            accounts.set_blocked(app.config["AUTH_DB"], user_id, blocked, current_user()["id"])
            record_audit("user_block" if blocked else "user_unblock", "user", user_id)
            persist()
            flash("Учётная запись заблокирована." if blocked else "Учётная запись разблокирована.", "success")
        except ValueError as exc:
            flash(str(exc), "error")
        return redirect(url_for("admin_users"))

    @app.get("/admin/users/<int:user_id>/activity")
    def admin_user_activity(user_id):
        target = accounts.get_user(app.config["AUTH_DB"], user_id)
        if not target:
            abort(404)
        events = [event for event in reversed(db().audit_log)
                  if event.get("user_id") == target["id"]
                  or event.get("user") in (target["username"], target["display_name"])]
        return render_template("user_activity.html", target=target, events=events[:300])

    @app.context_processor
    def inject_user_context():
        actor = current_user()
        return {"current_user": actor,
                "unread_notifications": notifications.unread_count(app.config["AUTH_DB"], actor["id"]) if actor else 0}

    @app.before_request
    def enforce_authentication_and_roles():
        if request.endpoint in ("login", "static") or request.endpoint is None:
            return
        user_id = session.get("user_id")
        if not user_id:
            return redirect(url_for("login", next=request.full_path))
        actor = accounts.get_user(app.config["AUTH_DB"], user_id)
        if not actor or actor["is_blocked"]:
            session.clear()
            flash("Учётная запись недоступна. Обратитесь к администратору.", "error")
            return redirect(url_for("login"))
        g.current_user = actor
        role = actor["role"]
        endpoint = request.endpoint
        admin_only = {"analytics_view", "export_analytics", "audit_view", "admin_users",
                      "admin_user_role", "admin_user_block", "admin_user_activity", "archived_orders_view", "archive_order_view", "restore_order_view",
                      "create_client", "create_car", "assign_order", "cancel_order_view"}
        if endpoint in admin_only and role != "admin":
            abort(403)
        if endpoint == "masters_view" and role not in ("admin", "master"):
            abort(403)
        if endpoint == "start_order" and role not in ("admin", "master"):
            abort(403)
        if endpoint == "create_order_view" and role not in ("admin", "client"):
            abort(403)
        allowed = {"index", "orders_view", "export_orders", "masters_view", "start_order",
                   "create_order_view", "profile", "profile_password", "notifications_view",
                   "notifications_read_all", "notification_read", "logout", "analytics_view",
                   "export_analytics", "audit_view", "admin_users", "admin_user_role",
                   "admin_user_block", "admin_user_activity", "archived_orders_view", "archive_order_view", "restore_order_view", "create_client", "create_car",
                   "edit_order", "assign_order", "cancel_order_view"}
        if role != "admin" and endpoint not in allowed:
            abort(403)
        if role == "master" and endpoint in {"edit_order", "assign_order", "cancel_order_view", "create_order_view"}:
            abort(403)
        if role == "client" and endpoint in {"edit_order", "assign_order", "start_order", "cancel_order_view",
                                             "create_client", "create_car"}:
            abort(403)
        order_id = (request.view_args or {}).get("order_id")
        if order_id is not None and role != "admin":
            order = db().orders.get(order_id)
            if not order:
                abort(404)
            if role == "client" and order.client_id != actor["linked_id"]:
                abort(404)
            if role == "master" and order.master_id != actor["linked_id"]:
                abort(404)

    @app.errorhandler(404)
    def not_found(_error):
        flash("Запрошенная запись или страница не найдена.", "error")
        return redirect(url_for("orders_view"))

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
