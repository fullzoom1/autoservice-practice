"""Flask UI for autoservice: orders, search, analytics, exports and audit."""
import csv
import io
import os
from flask import Flask, flash, redirect, render_template, request, url_for, Response

import config
from modules import directories, orders, dispatcher, estimate, search, analytics, audit
from modules.db import Storage
from modules.errors import AppError
from modules.models import need_text, CATEGORIES, STATUSES


def create_app(storage=None):
    app = Flask(__name__)
    app.secret_key = os.environ.get("FLASK_SECRET_KEY", "local-development-key")
    if storage is None:
        storage = Storage.load(config.DATA_FILE) if os.path.exists(config.DATA_FILE) else Storage()
    app.config["STORAGE"] = storage

    def db():
        return app.config["STORAGE"]

    def persist():
        db().save(config.DATA_FILE)

    def order_filters():
        allowed = ("q", "status", "category", "master_id", "client_id",
                   "date_from", "date_to", "min_total", "max_total", "sort_by", "direction")
        return {key: request.args.get(key, ("id" if key == "sort_by" else "asc" if key == "direction" else "")) for key in allowed}

    def filtered_orders():
        try:
            return search.search_orders(db(), **order_filters())
        except AppError as exc:
            flash(str(exc), "error")
            return []

    @app.get("/")
    def index():
        return redirect(url_for("orders_view"))

    @app.get("/orders")
    def orders_view():
        items = filtered_orders()
        return render_template(
            "orders_list.html", orders=items, clients=directories.list_clients(db()),
            cars=directories.list_cars(db()), services=db().services.values(),
            client_map=db().clients, car_map=db().cars, masters=db().masters.values(),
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
            audit.record(db(), "create", "client", client.id, after={"full_name": client.full_name, "phone": client.phone})
            persist()
            flash(f"Клиент «{client.full_name}» создан.", "success")
        except AppError as exc:
            audit.record(db(), "create", "client", result="error", details=str(exc))
            persist()
            flash(str(exc), "error")
        return redirect(url_for("orders_view"))

    @app.post("/cars")
    def create_car():
        try:
            car = directories.add_car(db(), int(request.form["client_id"]), request.form.get("brand", ""),
                                      request.form.get("model", ""), request.form.get("plate", ""))
            audit.record(db(), "create", "car", car.id, after={"plate": car.plate, "client_id": car.client_id})
            persist()
            flash(f"Автомобиль {car.plate} добавлен.", "success")
        except (AppError, ValueError, KeyError) as exc:
            audit.record(db(), "create", "car", result="error", details=str(exc))
            persist()
            flash(str(exc) or "Проверьте данные автомобиля.", "error")
        return redirect(url_for("orders_view"))

    @app.post("/orders")
    def create_order_view():
        try:
            order = orders.create_order(db(), int(request.form["client_id"]), int(request.form["car_id"]),
                                        request.form.get("category", ""), request.form.get("problem", ""))
            service_id = request.form.get("service_id")
            if service_id:
                orders.add_service(db(), order.id, int(service_id))
            audit.record(db(), "create", "order", order.id,
                         after={"status": order.status, "category": order.category, "problem": order.problem})
            persist()
            flash(f"Заявка №{order.id} создана.", "success")
        except (AppError, ValueError, KeyError) as exc:
            audit.record(db(), "create", "order", result="error", details=str(exc))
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
            audit.record(db(), "update", "order", order_id, before=before, after={"problem": order.problem})
            persist()
            flash(f"Заявка №{order_id} обновлена.", "success")
        except AppError as exc:
            audit.record(db(), "update", "order", order_id, result="error", details=str(exc))
            persist()
            flash(str(exc), "error")
        return redirect(url_for("orders_view"))

    @app.post("/orders/<int:order_id>/assign")
    def assign_order(order_id):
        try:
            order = orders.get_order(db(), order_id)
            before = {"status": order.status, "master_id": order.master_id}
            master = orders.send_to_approval(db(), order_id)
            audit.record(db(), "assign_master", "order", order_id, before=before,
                         after={"status": order.status, "master_id": order.master_id})
            persist()
            flash(f"Назначен мастер: {master.full_name}.", "success")
        except AppError as exc:
            audit.record(db(), "assign_master", "order", order_id, result="error", details=str(exc))
            persist()
            flash(str(exc), "error")
        return redirect(url_for("orders_view"))

    @app.post("/orders/<int:order_id>/start")
    def start_order(order_id):
        try:
            order = orders.get_order(db(), order_id)
            before = {"status": order.status}
            orders.start_work(db(), order_id)
            audit.record(db(), "start_work", "order", order_id, before=before, after={"status": order.status})
            persist()
            flash("Работы начаты, запчасти списаны со склада.", "success")
        except AppError as exc:
            audit.record(db(), "start_work", "order", order_id, result="error", details=str(exc))
            persist()
            flash(str(exc), "error")
        return redirect(url_for("orders_view"))

    @app.post("/orders/<int:order_id>/cancel")
    def cancel_order_view(order_id):
        try:
            order = orders.get_order(db(), order_id)
            before = {"status": order.status, "parts_written_off": order.parts_written_off}
            orders.cancel_order(db(), order_id)
            audit.record(db(), "cancel", "order", order_id, before=before,
                         after={"status": order.status, "parts_written_off": order.parts_written_off})
            persist()
            flash("Заявка отменена. Списанные детали автоматически не возвращались.", "success")
        except AppError as exc:
            audit.record(db(), "cancel", "order", order_id, result="error", details=str(exc))
            persist()
            flash(str(exc), "error")
        return redirect(url_for("orders_view"))

    @app.get("/masters")
    def masters_view():
        return render_template("masters.html", masters=dispatcher.master_report(db()))

    @app.errorhandler(404)
    def not_found(_error):
        flash("Запрошенная запись или страница не найдена.", "error")
        return redirect(url_for("orders_view"))

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
