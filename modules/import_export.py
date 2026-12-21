"""Validated, idempotent imports for the autoservice JSON storage."""
import csv, hashlib, io, json
from modules.models import Client, Car, Master, Service, Part, Order
from modules.errors import AppError

REQUIRED = {"clients": {"full_name", "phone"}, "cars": {"client_id", "brand", "model", "plate"},
            "masters": {"full_name", "skills", "max_load"}, "services": {"name", "category", "norm_hours"},
            "parts": {"name", "price", "stock"}}

def parse_file(filename, raw):
    ext = filename.rsplit(".", 1)[-1].lower()
    if ext == "json":
        data = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(data, dict) or not isinstance(data.get("records"), list):
            raise AppError("JSON должен содержать объект с массивом records.")
        return data.get("entity"), data["records"]
    if ext == "csv":
        text = raw.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text), delimiter=";" if ";" in text.splitlines()[0] else ",")
        return None, list(reader)
    if ext == "xlsx":
        try:
            from openpyxl import load_workbook
        except ImportError as exc:
            raise AppError("Для XLSX установите openpyxl.") from exc
        book = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        sheet = book.active
        rows = list(sheet.iter_rows(values_only=True))
        if not rows: return None, []
        headers = [str(x).strip() for x in rows[0]]
        return None, [dict(zip(headers, row)) for row in rows[1:] if any(v is not None for v in row)]
    raise AppError("Поддерживаются только CSV, XLSX и JSON.")

def preview_import(storage, filename, raw):
    digest = hashlib.sha256(raw).hexdigest()
    entity, records = parse_file(filename, raw)
    if entity is None:
        stem = filename.rsplit("/", 1)[-1].rsplit(".", 1)[0].lower()
        entity = stem if stem in REQUIRED else None
    if entity not in REQUIRED:
        raise AppError("Для CSV/XLSX назовите файл clients.csv, cars.csv, masters.csv, services.csv или parts.csv; для JSON укажите entity.")
    errors, accepted, seen = [], [], set()
    for line, row in enumerate(records, 2):
        missing = REQUIRED[entity] - set(row)
        if missing:
            errors.append({"line": line, "reason": "Нет обязательных полей: " + ", ".join(sorted(missing))}); continue
        try:
            values = dict(row)
            if entity == "clients":
                obj = Client(0, str(values["full_name"]), str(values["phone"]))
                key = ("phone", obj.phone)
                duplicate = any(x.phone == obj.phone for x in storage.clients.values())
            elif entity == "cars":
                obj = Car(0, int(values["client_id"]), str(values["brand"]), str(values["model"]), str(values["plate"]))
                if obj.client_id not in storage.clients: raise ValueError("Клиент не найден")
                key=("plate",obj.plate); duplicate=any(x.plate == obj.plate for x in storage.cars.values())
            elif entity == "masters":
                skills=values["skills"] if isinstance(values["skills"],list) else str(values["skills"]).split("|")
                obj=Master(0,str(values["full_name"]),skills,float(values["max_load"]))
                key=("master",obj.full_name.casefold()); duplicate=any(x.full_name.casefold()==obj.full_name.casefold() for x in storage.masters.values())
            elif entity == "services":
                obj=Service(0,str(values["name"]),str(values["category"]),float(values["norm_hours"]),values.get("hour_rate",1500))
                key=("service",obj.name.casefold()); duplicate=any(x.name.casefold()==obj.name.casefold() for x in storage.services.values())
            else:
                obj=Part(0,str(values["name"]),values["price"],int(values["stock"]))
                key=("part",obj.name.casefold()); duplicate=any(x.name.casefold()==obj.name.casefold() for x in storage.parts.values())
            if duplicate or key in seen: raise ValueError("Дубликат записи")
            seen.add(key); accepted.append({"line":line,"values":values})
        except Exception as exc:
            errors.append({"line":line,"reason":str(exc)})
    return {"hash":digest,"entity":entity,"accepted":accepted,"errors":errors,"total":len(records)}

def apply_import(storage, preview):
    entity=preview["entity"]; created=0
    with storage.transaction():
        for item in preview["accepted"]:
            v=item["values"]; ident=storage.next_id(entity)
            if entity=="clients": obj=Client(ident,str(v["full_name"]),str(v["phone"]))
            elif entity=="cars": obj=Car(ident,int(v["client_id"]),str(v["brand"]),str(v["model"]),str(v["plate"]))
            elif entity=="masters": obj=Master(ident,str(v["full_name"]),v["skills"] if isinstance(v["skills"],list) else str(v["skills"]).split("|"),float(v["max_load"]))
            elif entity=="services": obj=Service(ident,str(v["name"]),str(v["category"]),float(v["norm_hours"]),v.get("hour_rate",1500))
            else: obj=Part(ident,str(v["name"]),v["price"],int(v["stock"]))
            getattr(storage,entity)[ident]=obj; created+=1
    return created
