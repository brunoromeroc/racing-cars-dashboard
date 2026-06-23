"""
Parser de la planilla 'inversion'. La planilla cruda es inparseable, asi que
Racing Cars mantiene en ella TABS ESTRUCTURADAS con columnas fijas (las crea
tools/seed_inversion.py). Esquema:

  GastosFijos : concepto | monto_usd
  Trabados    : vehiculo | valor_usd
  Stock       : marca | anio | modelo | costo | venta | liqui | publi | fecha_ingreso
  Ventas      : mes | anio | cantidad | ganancia_usd | ganancia_cargada
  Comisiones  : persona | concepto | monto         (persona = santi|jose)
  Retiros     : descripcion | fecha | monto_usd

EXCEPCION: los acreedores (inversores) NO se leen de una tab Dash_, sino EN
VIVO de la hoja cruda 'INVERSION INICIAL' (seccion ACREEDORES). Asi Kevin/Bruno
editan la planilla normal y el dashboard refleja el cambio sin doble carga.
Ver _acreedores_crudo().

Devuelve un dict con la forma del DATA.inv del prototipo (claves ASCII).
"""
from __future__ import annotations

import pandas as pd

from . import sheets
from .formato import mes_a_numero

# Prefijo de las tabs del dashboard, para no colisionar con las hojas crudas
# de la planilla (STOCK, VENTAS, etc.) ni confundir a quien la edita.
PREFIJO = "Dash_"
# Acreedores ya NO se lee de Dash_: se parsea en vivo de la hoja cruda
# 'INVERSION INICIAL' (ver _acreedores_crudo). El resto sigue en tabs Dash_.
TABS = ["GastosFijos", "Trabados", "Stock", "Ventas", "Comisiones", "Retiros"]

# Hoja cruda real que editan Kevin/Bruno. La seccion de inversores arranca en
# la fila cuyo encabezado es 'ACREEDORES' y termina en la fila 'CUOTAS A PAGAR'
# (que ya es un total, no un inversor).
HOJA_CRUDA = "INVERSION INICIAL"
SENTINEL_FIN = "cuotas a pagar"

_VERDADERO = {"true", "verdadero", "si", "sí", "x", "1", "1.0", "yes"}


def _tab(nombre: str) -> pd.DataFrame:
    df = sheets.read_tabla("inversion", PREFIJO + nombre, header_row=0)
    df.columns = [str(c).strip().lower() for c in df.columns]
    return df.dropna(how="all")


def _num(s):
    return pd.to_numeric(s, errors="coerce").fillna(0.0)


def _num1(v) -> float:
    """Version escalar de _num: una sola celda a float (NaN -> 0)."""
    n = pd.to_numeric(v, errors="coerce")
    return 0.0 if pd.isna(n) else float(n)


def _bool(v) -> bool:
    return str(v).strip().lower() in _VERDADERO


def _fecha_iso(v):
    d = pd.to_datetime(v, errors="coerce", dayfirst=True)
    return None if pd.isna(d) else d.strftime("%Y-%m-%d")


def _idx_col(fila: list, *claves: str):
    """Indice de la 1ra celda cuyo texto (lower/strip) matchea alguna clave.

    Para claves de 1 caracter (ej '%') exige match exacto; para claves mas
    largas alcanza con que la clave este contenida en la celda.
    """
    for i, v in enumerate(fila):
        t = str(v).strip().lower()
        for k in claves:
            if k == t or (len(k) > 1 and k in t):
                return i
    return None


def _numerar_duplicados(acre: list[dict]) -> list[dict]:
    """CHINGOLO repetido -> 'CHINGOLO (1)' / 'CHINGOLO (2)' (como en la cruda)."""
    from collections import Counter
    total = Counter(a["nombre"] for a in acre)
    visto: Counter = Counter()
    for a in acre:
        if total[a["nombre"]] > 1:
            visto[a["nombre"]] += 1
            a["nombre"] = f'{a["nombre"]} ({visto[a["nombre"]]})'
    return acre


def _acreedores_crudo() -> list[dict]:
    """Parsea los inversores en vivo desde la hoja 'INVERSION INICIAL'.

    Recorre desde el encabezado 'ACREEDORES' hasta la fila 'CUOTAS A PAGAR'.
    Toma montos/intereses en valor absoluto (en la planilla son deudas, van
    en negativo) y el % viene como fraccion (0.015 -> 1.50%).
    """
    raw = sheets.read_raw("inversion", HOJA_CRUDA)

    fila_h = col_nombre = None
    for i in range(len(raw)):
        for j, v in enumerate(raw.iloc[i].tolist()):
            if str(v).strip().lower() == "acreedores":
                fila_h, col_nombre = i, j
                break
        if fila_h is not None:
            break
    if fila_h is None:
        return []

    h = raw.iloc[fila_h].tolist()
    col_monto = _idx_col(h, "monto")
    col_pct = _idx_col(h, "%")
    col_int = _idx_col(h, "interes", "interés")
    col_fecha = _idx_col(h, "fecha de pago")

    out: list[dict] = []
    for i in range(fila_h + 1, len(raw)):
        fila = raw.iloc[i].tolist()
        nombre = str(fila[col_nombre]).strip() if col_nombre is not None else ""
        if nombre.lower() == SENTINEL_FIN:
            break
        if not nombre or nombre.lower() == "nan":
            continue
        monto = abs(_num1(fila[col_monto])) if col_monto is not None else 0.0
        if monto == 0:
            continue  # filas sin capital prestado (ej. PAPA KEVIN en 0)
        out.append({
            "nombre": nombre.upper(),
            "monto_usd": monto,
            "interes_pct": (abs(_num1(fila[col_pct])) * 100
                            if col_pct is not None else 0.0),
            "interes_mensual_usd": (abs(_num1(fila[col_int]))
                                    if col_int is not None else 0.0),
            "ultima_fecha_pago": (_fecha_iso(fila[col_fecha])
                                  if col_fecha is not None else None),
        })
    return _numerar_duplicados(out)


def _acreedores_dash() -> list[dict]:
    """Fallback (modo local / cruda ausente): lee la tab Dash_Acreedores."""
    a = sheets.read_tabla("inversion", PREFIJO + "Acreedores", header_row=0)
    a.columns = [str(c).strip().lower() for c in a.columns]
    a = a.dropna(how="all")
    if not len(a):
        return []
    a["monto_usd"] = _num(a.get("monto_usd"))
    a["interes_pct"] = _num(a.get("interes_pct"))
    a["interes_mensual_usd"] = _num(a.get("interes_mensual_usd"))
    out: list[dict] = []
    for _, r in a.iterrows():
        if not str(r.get("nombre", "")).strip():
            continue
        out.append({
            "nombre": str(r["nombre"]).strip(),
            "monto_usd": float(r["monto_usd"]),
            "interes_pct": float(r["interes_pct"]),
            "interes_mensual_usd": float(r["interes_mensual_usd"]),
            "ultima_fecha_pago": _fecha_iso(r.get("ultima_fecha_pago")),
        })
    return out


def cargar_inversion() -> dict:
    inv = {"acreedores": [], "gastos_fijos": [], "vehiculos_trabados": [],
           "stock_activo": [], "ventas_historicas": [], "retiros": [],
           "comisiones_santi": [], "comisiones_jose": [], "errores": []}
    tablas = {}
    for t in TABS:
        try:
            tablas[t] = _tab(t)
        except Exception as e:  # noqa: BLE001  (tab faltante = setup pendiente)
            tablas[t] = pd.DataFrame()
            inv["errores"].append(f"{t}: {e}")

    # Inversores: en vivo desde la hoja cruda; si no esta (modo local), Dash_.
    try:
        if HOJA_CRUDA in sheets.listar_hojas("inversion"):
            inv["acreedores"] = _acreedores_crudo()
        if not inv["acreedores"]:
            inv["acreedores"] = _acreedores_dash()
    except Exception as e:  # noqa: BLE001  (no romper el dashboard por la cruda)
        inv["errores"].append(f"Acreedores: {e}")
        inv["acreedores"] = _acreedores_dash()

    g = tablas["GastosFijos"]
    if len(g):
        g["monto_usd"] = _num(g.get("monto_usd"))
        for _, r in g.iterrows():
            if str(r.get("concepto", "")).strip():
                inv["gastos_fijos"].append({
                    "concepto": str(r["concepto"]).strip(),
                    "monto_usd": float(r["monto_usd"]),
                })

    tr = tablas["Trabados"]
    if len(tr):
        tr["valor_usd"] = _num(tr.get("valor_usd"))
        for _, r in tr.iterrows():
            if str(r.get("vehiculo", "")).strip():
                inv["vehiculos_trabados"].append({
                    "vehiculo": str(r["vehiculo"]).strip(),
                    "valor_usd": float(r["valor_usd"]),
                })

    s = tablas["Stock"]
    if len(s):
        for c in ["anio", "costo", "venta", "liqui"]:
            s[c] = _num(s.get(c))
        for _, r in s.iterrows():
            if not str(r.get("modelo", "")).strip() and not str(r.get("marca", "")).strip():
                continue
            inv["stock_activo"].append({
                "marca": str(r.get("marca", "")).strip(),
                "anio": int(r["anio"]) if r["anio"] else None,
                "modelo": str(r.get("modelo", "")).strip(),
                "costo": float(r["costo"]),
                "venta": float(r["venta"]),
                "liqui": float(r["liqui"]),
                "publi": _bool(r.get("publi")),
                "fecha_ingreso": _fecha_iso(r.get("fecha_ingreso")),
            })

    v = tablas["Ventas"]
    if len(v):
        v["cantidad"] = _num(v.get("cantidad"))
        v["ganancia_usd"] = _num(v.get("ganancia_usd"))
        for _, r in v.iterrows():
            if not str(r.get("mes", "")).strip():
                continue
            inv["ventas_historicas"].append({
                "mes": str(r["mes"]).strip(),
                "anio": int(pd.to_numeric(r.get("anio"), errors="coerce") or 0),
                "cantidad": int(r["cantidad"]),
                "ganancia_usd": float(r["ganancia_usd"]),
                "ganancia_cargada": _bool(r.get("ganancia_cargada")),
            })

    cm = tablas["Comisiones"]
    if len(cm):
        cm["monto"] = _num(cm.get("monto"))
        for _, r in cm.iterrows():
            persona = str(r.get("persona", "")).strip().lower()
            item = {"concepto": str(r.get("concepto", "")).strip(),
                    "monto": float(r["monto"])}
            if persona == "santi":
                inv["comisiones_santi"].append(item)
            elif persona == "jose":
                inv["comisiones_jose"].append(item)

    rt = tablas["Retiros"]
    if len(rt):
        rt["monto_usd"] = _num(rt.get("monto_usd"))
        for _, r in rt.iterrows():
            if str(r.get("descripcion", "")).strip():
                inv["retiros"].append({
                    "descripcion": str(r["descripcion"]).strip(),
                    "fecha": _fecha_iso(r.get("fecha")),
                    "monto_usd": float(r["monto_usd"]),
                })

    inv["totales"] = _totales(inv)
    return inv


def _totales(inv: dict) -> dict:
    acreedores = sum(a["monto_usd"] for a in inv["acreedores"])
    interes_mensual = sum(a["interes_mensual_usd"] for a in inv["acreedores"])
    gastos_fijos = sum(x["monto_usd"] for x in inv["gastos_fijos"])
    trabados = sum(x["valor_usd"] for x in inv["vehiculos_trabados"])
    stock = inv["stock_activo"]
    ventas = inv["ventas_historicas"]

    cargadas = [v for v in ventas if v["ganancia_cargada"]]
    sin_cargar = [
        f"{v['mes']} {v['anio']}"
        for v in ventas if v["cantidad"] > 0 and not v["ganancia_cargada"]
    ]
    santi = sum(c["monto"] for c in inv["comisiones_santi"])
    jose = sum(c["monto"] for c in inv["comisiones_jose"])

    return {
        "acreedores": acreedores,
        "interes_mensual": interes_mensual,
        "gastos_fijos": gastos_fijos,
        "trabados": trabados,
        "stock_costo": sum(s["costo"] for s in stock),
        "stock_venta": sum(s["venta"] for s in stock),
        "stock_liqui": sum(s["liqui"] for s in stock),
        "stock_count": len(stock),
        "ventas_cantidad_total": sum(v["cantidad"] for v in ventas),
        "ventas_ganancia_total_cargada": sum(v["ganancia_usd"] for v in cargadas),
        "ventas_cantidad_cargada": sum(v["cantidad"] for v in cargadas),
        "ventas_meses_cargados": len(cargadas),
        "ventas_meses_sin_cargar": sin_cargar,
        "retiros_total": sum(r["monto_usd"] for r in inv["retiros"]),
        "santi_saldo": santi,
        "jose_saldo": jose,
    }


def hay_datos(inv: dict) -> bool:
    return bool(inv["acreedores"] or inv["stock_activo"] or inv["ventas_historicas"])
