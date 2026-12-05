from fastapi import FastAPI
from fastapi.responses import HTMLResponse
import yfinance as yf
import pandas as pd
import ta
from datetime import datetime
import pytz

app = FastAPI()

ACTIVOS = {
    "MNQ": {"proxy": "QQQ", "futuro": "NQ=F", "nombre": "Micro Nasdaq (MNQ)", "valor_punto": 2.0, "max_contratos": 20},
    "MES": {"proxy": "SPY", "futuro": "ES=F", "nombre": "Micro S&P 500 (MES)", "valor_punto": 5.0, "max_contratos": 20},
    "MGC": {"proxy": "GLD", "futuro": "GC=F", "nombre": "Micro Oro (MGC)", "valor_punto": 10.0, "max_contratos": 20}
}

RIESGO_MAX_OPERACION = 150.0

def estado_mercado_ny():
    ny_tz = pytz.timezone("America/New_York")
    ahora = datetime.now(ny_tz)
    dia = ahora.weekday()
    hora = ahora.hour
    if dia == 5 or (dia == 4 and hora >= 17) or (dia == 6 and hora < 18):
        return "CERRADO (Abre Dom 6:00 PM NY)"
    if hora == 17:
        return "PAUSA DIARIA (Abre 6:00 PM NY)"
    return "ABIERTO EN VIVO 🟢"

@app.get("/api/precios")
def listar_precios():
    datos = []
    estado = estado_mercado_ny()
    for codigo, info in ACTIVOS.items():
        try:
            hist_fut = yf.Ticker(info["futuro"]).history(period="5d", interval="1h")
            precio_fut = float(hist_fut["Close"].iloc[-1])
            prev_fut = float(hist_fut["Close"].iloc[-2])
            cambio = ((precio_fut - prev_fut) / prev_fut) * 100
            datos.append({
                "simbolo": codigo,
                "nombre": info["nombre"],
                "precio": round(precio_fut, 2),
                "cambio": round(cambio, 2),
                "estado": estado
            })
        except Exception:
            datos.append({
                "simbolo": codigo,
                "nombre": info["nombre"],
                "precio": 0.0,
                "cambio": 0.0,
                "estado": estado
            })
    return datos

@app.get("/api/analizar/{simbolo}")
def analizar_futuro(simbolo: str, tiempo: str = "5m"):
    info = ACTIVOS.get(simbolo, ACTIVOS["MNQ"])
    try:
        df = yf.Ticker(info["proxy"]).history(period="5d", interval=tiempo)
        fut = yf.Ticker(info["futuro"]).history(period="5d", interval="1h")
        
        precio_proxy = float(df["Close"].iloc[-1])
        precio_futuro = float(fut["Close"].iloc[-1])
        factor_escala = precio_futuro / precio_proxy

        ema9 = ta.trend.EMAIndicator(df["Close"], window=9).ema_indicator().iloc[-1]
        ema21 = ta.trend.EMAIndicator(df["Close"], window=21).ema_indicator().iloc[-1]
        rsi = ta.momentum.RSIIndicator(df["Close"], window=14).rsi().iloc[-1]
        atr_proxy = ta.volatility.AverageTrueRange(df["High"], df["Low"], df["Close"], window=14).average_true_range().iloc[-1]

        atr_puntos = atr_proxy * factor_escala
        sl_puntos = max(8.0, min(round(atr_puntos * 1.5, 1), 35.0))
        tp_puntos = round(sl_puntos * 2.0, 1)

        riesgo_por_contrato = sl_puntos * info["valor_punto"]
        contratos = int(RIESGO_MAX_OPERACION // riesgo_por_contrato)
        contratos = max(1, min(contratos, info["max_contratos"]))
        riesgo_total = round(contratos * riesgo_por_contrato, 2)
        ganancia_estimada = round(contratos * tp_puntos * info["valor_punto"], 2)

        if ema9 > ema21 and 45 <= rsi <= 68:
            direccion = "LONG / COMPRA 🟢"
            motivo = "Tendencia alcista (EMA 9 > EMA 21) con fuerza sana"
        elif ema9 < ema21 and 32 <= rsi <= 55:
            direccion = "SHORT / VENTA 🔴"
            motivo = "Tendencia bajista (EMA 9 < EMA 21) con presión vendedora"
        elif rsi < 30:
            direccion = "LONG / COMPRA 🟢"
            motivo = "Rebote por sobreventa extrema (RSI < 30)"
        elif rsi > 70:
            direccion = "SHORT / VENTA 🔴"
            motivo = "Retroceso por sobrecompra extrema (RSI > 70)"
        else:
            direccion = "ESPERAR / RANGO 🟡"
            motivo = "Mercado lateral sin cruce claro (Protege tu Drawdown)"

        return {
            "activo": info["nombre"],
            "precio": round(precio_futuro, 2),
            "direccion": direccion,
            "motivo": motivo,
            "rsi": round(rsi, 1),
            "sl_puntos": sl_puntos,
            "tp_puntos": tp_puntos,
            "contratos": contratos,
            "riesgo_usd": riesgo_total,
            "ganancia_usd": ganancia_estimada,
            "tiempo": tiempo,
            "estado": estado_mercado_ny()
        }
    except Exception as e:
        return {"error": str(e)}

@app.get("/", response_class=HTMLResponse)
def servir_interfaz():
    with open("index.html", "r", encoding="utf-8") as f:
        return f.read()
