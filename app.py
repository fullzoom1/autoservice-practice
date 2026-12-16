"""Flask UI for the existing autoservice domain modules."""
import os
from flask import Flask, flash, redirect, render_template, request, url_for

import config
from demo_data import make_demo_data
from modules import directories, orders, dispatcher, estimate
from modules.db import Storage
from modules.errors import AppError
from modules.models import need_text


def create_app(storage=None):
    app = Flask(__name__)
    app.secret_key = os.environ.get("FLASK_SECRET_KEY", "local-development-key")
    if storage is None:
        if os.path.exists(config.DATA_FILE):
            storage = Storage.load(config.DATA_FILE)
        else:
            storage = Storage()
    app.config["STORAGE"] = storage

    def db():
        return app.config["STORAGE"]

    def persist():
        db().save(config.DATA_FILE)

    @app.get("/")
    def index():
        return redirect(url_for("orders_view"))

    @app.get("/orders")
    def orders_view():
        status = request.args.get("status") or None
        items = orders.list_orders(db(), status=status)
        return render_template(
            "orders_list.html", orders=items, clients=directories.list_clients(db()),
            cars=directories.list_cars(db()), services=db().services.values(),
            client_map=db().clients, car_map=db().cars,
            statuses=__import__("modules.models", fromlist=["STATUSES"]).STATUSES,
            estimate=estimate.get_estimate,
        )

    @app.post("/clients")
    def create_client():
        try:
            client = directories.add_client(db(), request.form.get("full_name", ""), request.form.get("phone", ""))
            persist()
            flash(f"Клиент «{client.full_name}» создан.", "success")
        except AppError as exc:
            flash(str(exc), "error")
        return redirect(url_for("orders_view"))

    @app.post("/cars")
    def create_car():
        try:
            car = directories.add_car(db(), int(request.form["client_id"]), request.form.get("brand", ""),
                                      request.form.get("model", ""), request.form.get("plate", ""))
            persist()
            flash(f"Автомобиль {car.plate} добавлен.", "success")
        except (AppError, ValueError, KeyError) as exc:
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
            persist()
            flash(f"Заявка №{order.id} создана.", "success")
        except (AppError, ValueError, KeyError) as exc:
            flash(str(exc) or "Проверьте данные заявки.", "error")
        return redirect(url_for("orders_view"))

    @app.post("/orders/<int:order_id>/edit")
    def edit_order(order_id):
        try:
            order = orders.get_order(db(), order_id)
            if not order.is_editable():
                raise AppError("Редактировать можно только новую заявку.")
            order.problem = need_text(request.form.get("problem", ""), "описание проблемы")
            persist()
            flash(f"Заявка №{order_id} обновлена.", "success")
        except AppError as exc:
            flash(str(exc), "error")
        return redirect(url_for("orders_view"))

    @app.post("/orders/<int:order_id>/assign")
    def assign_order(order_id):
        try:
            master = orders.send_to_approval(db(), order_id)
            persist()
            flash(f"Назначен мастер: {master.full_name}.", "success")
        except AppError as exc:
            flash(str(exc), "error")
        return redirect(url_for("orders_view"))

    @app.post("/orders/<int:order_id>/start")
    def start_order(order_id):
        try:
            orders.start_work(db(), order_id)
            persist()
            flash("Работы начаты, запчасти списаны со склада.", "success")
        except AppError as exc:
            flash(str(exc), "error")
        return redirect(url_for("orders_view"))

    @app.post("/orders/<int:order_id>/cancel")
    def cancel_order_view(order_id):
        try:
            orders.cancel_order(db(), order_id)
            persist()
            flash("Заявка отменена. Списанные детали автоматически не возвращались.", "success")
        except AppError as exc:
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
