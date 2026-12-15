# ошибки программы (бизнес-логика не знает про интерфейс, только бросает эти ошибки)

class AppError(Exception):
    pass

# неверные данные (пустое имя, минус в количестве и т.д.)
class ValidationError(AppError):
    pass

# объект не найден
class NotFoundError(AppError):
    pass

# операция сейчас невозможна (не тот статус, не хватает запчастей и т.д.)
class OperationError(AppError):
    pass
