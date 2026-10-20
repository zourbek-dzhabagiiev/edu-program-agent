"""Маршруты API по файлам. Порядок в ROUTERS сохраняет порядок маршрутов: /export/zip и /export/pptx раньше /export/{fmt}."""
from app.api.routes import exports, projects, run, system

ROUTERS = (system.router, projects.router, run.router, exports.router)
