from datetime import date, datetime


def get_periodo_from_date(d: date | datetime) -> str:
    """Devuelve el periodo en formato YYYY-MM."""
    return d.strftime("%Y-%m")


def parse_periodo(periodo: str) -> tuple[int, int]:
    """Convierte un periodo 'YYYY-MM' en (año, mes)."""
    try:
        anio, mes = (int(p) for p in periodo.split("-"))
    except (ValueError, AttributeError):
        raise ValueError(f"Formato de periodo inválido: '{periodo}' (esperado YYYY-MM)")
    if mes < 1 or mes > 12:
        raise ValueError(f"Mes inválido en periodo '{periodo}'")
    return anio, mes


def get_previous_periodo(periodo: str) -> str:
    """Devuelve el periodo inmediatamente anterior en formato YYYY-MM."""
    anio, mes = parse_periodo(periodo)
    if mes == 1:
        return f"{anio - 1:04d}-12"
    return f"{anio:04d}-{mes - 1:02d}"


def get_periodo_range(periodo: str) -> tuple[str, str]:
    """Devuelve (inicio, fin) del mes cubierto por el periodo YYYY-MM."""
    anio, mes = parse_periodo(periodo)
    primer_dia = date(anio, mes, 1)
    if mes == 12:
        ultimo_dia = date(anio, 12, 31)
    else:
        import calendar

        ultimo_dia = date(anio, mes, calendar.monthrange(anio, mes)[1])
    return primer_dia.isoformat(), ultimo_dia.isoformat()