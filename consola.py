"""SISBOT en la terminal.

Modos (variable MODO en el entorno o en .env):
    MODO=api       Claude responde usando los documentos (tiene costo).
    MODO=local     Responde un modelo local con Ollama, sin la API (gratis).
    MODO=hibrido   Local cuando la búsqueda es clara; la API solo para el resto.
    MODO=busqueda  Solo muestra los fragmentos recuperados (para revisar la
                   búsqueda). También: python consola.py --busqueda

Comandos: 'salir' termina; 'nuevo' borra el historial.
Para la interfaz web usa servidor.py.
"""

import sys

import anthropic

from sisbot import config
from sisbot.buscador import BuscadorQdrant, Busqueda
from sisbot.fuentes import campos_fuente, extracto, vigencia_pendiente
from sisbot.respondedor import crear_respondedor, leer_modo
from sisbot.respuesta import RespuestaRAG

MAX_CARACTERES_FRAGMENTO = 500


def leer_pregunta() -> str | None:
    """Devuelve la pregunta, o None si el usuario quiere salir."""
    try:
        pregunta = input("\nPregunta: ").strip()
    except (EOFError, KeyboardInterrupt):
        return None
    return None if pregunta.lower() == "salir" else pregunta


# ---------------------------------------------------------------------------
# Modo búsqueda (solo fragmentos, sin ningún modelo de lenguaje)
# ---------------------------------------------------------------------------

def mostrar_fragmentos(busqueda: Busqueda) -> None:
    """Imprime avisos, confianza y cada fragmento con los metadatos que existan."""
    print(f"\nConfianza de la búsqueda: {busqueda.confianza}")
    for aviso in busqueda.avisos:
        print(f"! {aviso}")

    for i, resultado in enumerate(busqueda.resultados, start=1):
        metadata = resultado.get("metadata") or {}
        rerank = f" | reranker {resultado['rerank']:.2f}" if "rerank" in resultado else ""
        print(
            f"\n[{i}] relevancia {resultado['relevancia']:.2f} | "
            f"similitud {resultado['score']:.3f}{rerank}"
        )
        for nombre, valor in campos_fuente(resultado):
            print(f"    {nombre + ':':<12}{valor}")

        vigencia = metadata.get("vigencia")
        if vigencia:
            marca = "⚠ " if vigencia_pendiente(metadata) else ""
            print(f"    {marca}Vigencia: {vigencia}")

        texto = extracto(resultado["texto"], busqueda.analisis.terminos, MAX_CARACTERES_FRAGMENTO)
        print(f"    Texto: {texto}")


def modo_busqueda(buscador: BuscadorQdrant) -> None:
    limite = config.leer_entero("RESULTADOS_POR_BUSQUEDA", 5)
    print("SISBOT — Modo búsqueda: solo fragmentos, sin modelos de lenguaje.")
    print("Escribe 'salir' para terminar.")

    while (pregunta := leer_pregunta()) is not None:
        if not pregunta:
            continue
        busqueda = buscador.buscar_detallado(pregunta, limite=limite)
        if busqueda.resultados:
            mostrar_fragmentos(busqueda)
        else:
            print("No se encontraron fragmentos relevantes.")


# ---------------------------------------------------------------------------
# Modos con respuesta redactada (api, local, hibrido)
# ---------------------------------------------------------------------------

ETIQUETA_MOTOR = {"api": "API de Claude", "local": "modelo local", "directa": "respuesta directa",
                  "busqueda": "fragmento sin redactar"}


def mostrar(respuesta: RespuestaRAG) -> None:
    print(f"\n[{ETIQUETA_MOTOR.get(respuesta.motor, respuesta.motor)}]")
    print(respuesta.texto)
    if respuesta.fuentes:
        print("\nFuentes:")
        for i, fuente in enumerate(respuesta.fuentes, start=1):
            print(f"  [{i}] {fuente['title']}")
            if fuente["vigencia_pendiente"]:
                print(f"      ⚠ Vigencia: {fuente['vigencia']}")


def modo_conversacion(buscador: BuscadorQdrant, modo: str) -> None:
    bot = crear_respondedor(buscador, modo)
    print(f"SISBOT listo ({bot.descripcion}).")
    print("Escribe 'nuevo' para reiniciar la conversación o 'salir' para terminar.")

    while (pregunta := leer_pregunta()) is not None:
        if not pregunta:
            continue
        if pregunta.lower() == "nuevo":
            bot.reiniciar()
            print("Conversación reiniciada.")
            continue

        try:
            mostrar(bot.conversar(pregunta))
        except anthropic.AuthenticationError:
            print("Error: la clave de la API no es válida.")
        except anthropic.RateLimitError:
            print("Error: límite de solicitudes alcanzado. Espera un momento.")
        except anthropic.APIStatusError as e:
            print(f"Error de la API ({e.status_code}): {e.message}")
        except anthropic.APIConnectionError:
            print("Error: no se pudo conectar con la API de Anthropic.")


def main() -> None:
    modo = "busqueda" if "--busqueda" in sys.argv else leer_modo()
    buscador = BuscadorQdrant()
    try:
        if modo == "busqueda":
            modo_busqueda(buscador)
        else:
            modo_conversacion(buscador, modo)
    finally:
        buscador.cerrar()


if __name__ == "__main__":
    main()
