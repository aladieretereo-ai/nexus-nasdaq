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
    minuto = ahora.minute
    if dia == 5 or (dia == 4 and hora >= 17) or (dia == 6 and hora < 18):
        return "CERRADO (Abre Dom 6:00 PM NY)"
    if hora == 17:
        return "PAUSA DIARIA (Abre 6:00 PM NY)"
    if (hora == 9 and minuto >= 30) or (10 <= hora <= 11):
        return "HORA DORADA NY 🔥 (Alto Volumen)"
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
        
        cierre_actual = float(df["Close"].iloc[-1])
        apertura_actual = float(df["Open"].iloc[-1])
        cierre_anterior = float(df["Close"].iloc[-2])
        minimo_anterior = float(df["Low"].iloc[-2])
        maximo_anterior = float(df["High"].iloc[-2])
        
        precio_futuro = float(fut["Close"].iloc[-1])
        factor_escala = precio_futuro / cierre_actual

        # Triple filtro institucional: EMA 9 (Gatillo), EMA 20 (Tendencia corta), EMA 50 (Tendencia macro)
        ema9 = ta.trend.EMAIndicator(df["Close"], window=9).ema_indicator().iloc[-1]
        ema20 = ta.trend.EMAIndicator(df["Close"], window=20).ema_indicator().iloc[-1]
        ema50 = ta.trend.EMAIndicator(df["Close"], window=50).ema_indicator().iloc[-1]
        rsi = ta.momentum.RSIIndicator(df["Close"], window=14).rsi().iloc[-1]
        atr_proxy = ta.volatility.AverageTrueRange(df["High"], df["Low"], df["Close"], window=14).average_true_range().iloc[-1]

        atr_puntos = atr_proxy * factor_escala
        sl_puntos = max(10.0, min(round(atr_puntos * 1.5, 1), 30.0))
        tp_puntos = round(sl_puntos * 2.0, 1)

        riesgo_por_contrato = sl_puntos * info["valor_punto"]
        contratos = max(1, min(int(RIESGO_MAX_OPERACION // riesgo_por_contrato), info["max_contratos"]))
        riesgo_total = round(contratos * riesgo_por_contrato, 2)
        ganancia_estimada = round(contratos * tp_puntos * info["valor_punto"], 2)

        # Evaluación del momento exacto de entrada (Gatillo)
        tendencia_alcista = (cierre_actual > ema20) and (ema20 > ema50)
        tendencia_bajista = (cierre_actual < ema20) and (ema20 < ema50)
        vela_verde_fuerte = (cierre_actual > apertura_actual) and (cierre_actual > cierre_anterior)
        vela_roja_fuerte = (cierre_actual < apertura_actual) and (cierre_actual < cierre_anterior)

        if tendencia_alcista and vela_verde_fuerte and (50 <= rsi <= 68):
            direccion = "ENTRAR COMPRA AHORA 🟢"
            motivo = "GATILLO CONFIRMADO: Tendencia alcista (EMA 20>50) + Vela de impulso"
        elif tendencia_bajista and vela_roja_fuerte and (32 <= rsi <= 50):
            direccion = "ENTRAR VENTA AHORA 🔴"
            motivo = "GATILLO CONFIRMADO: Tendencia bajista (EMA 20<50) + Vela de rechazo"
        elif tendencia_alcista:
            direccion = "ESPERAR GATILLO (ALCISTA) 🟡"
            motivo = "Tendencia es alcista, pero espera una vela verde de confirmación"
        elif tendencia_bajista:
            direccion = "ESPERAR GATILLO (BAJISTA) 🟡"
            motivo = "Tendencia es bajista, pero espera una vela roja de confirmación"
        else:
            direccion = "NO OPERAR / RANGO ⛔"
            motivo = "Mercado sin dirección clara (EMAs cruzadas). Protege tu cuenta"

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
