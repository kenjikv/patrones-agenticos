"""Pruebas sin red del patrón Paralelización (revisor de código)."""

import asyncio
import time
from types import SimpleNamespace

from agregador import Agregador
from comun import Traza
from comun.pruebas import ClienteGuion, respuesta_texto
from jurado import Jurado
from modelos_revision import Hallazgo, Hallazgos, ResultadoRevisor, Voto
from revisor_paralelo import RevisorParalelo
from revisores import PanelRevisores

CODIGO = "def f(x):\n    return x\n"


def hallazgo(linea: int, severidad: str, titulo: str) -> Hallazgo:
    return Hallazgo(linea=linea, severidad=severidad, titulo=titulo, explicacion="e", sugerencia="s")


def armar(cliente) -> RevisorParalelo:
    return RevisorParalelo(
        PanelRevisores.estandar(cliente), Jurado(cliente), Agregador(cliente), Traza(activa=False)
    )


# --------------------------------------------------------------------- jurado
def test_jurado_bloquea_por_mayoria_dos_a_uno():
    cliente = ClienteGuion([
        Voto(bloquear=True, motivo="inyección SQL"),
        Voto(bloquear=False, motivo="solo estilo"),
        Voto(bloquear=True, motivo="secreto en el código"),
    ])
    veredicto = asyncio.run(Jurado(cliente).votar(CODIGO, []))
    assert veredicto.bloquear
    assert (veredicto.votos_a_favor, veredicto.votos_en_contra) == (2, 1)
    assert len(veredicto.motivos) == 3


def test_jurado_fusiona_si_los_tres_votan_en_contra():
    cliente = ClienteGuion([Voto(bloquear=False, motivo="correcto")] * 3)
    veredicto = asyncio.run(Jurado(cliente).votar(CODIGO, []))
    assert not veredicto.bloquear
    assert (veredicto.votos_a_favor, veredicto.votos_en_contra) == (0, 3)


def test_jurado_bloquea_en_empate_por_un_juez_caido():
    veredicto = Jurado.contar([
        (Voto(bloquear=True, motivo="a"), 1.0),
        (Voto(bloquear=False, motivo="b"), 1.0),
        RuntimeError("se cayó la red"),
    ])
    assert veredicto.bloquear
    assert veredicto.errores == ["RuntimeError: se cayó la red"]


# ------------------------------------------------------------------ agregador
def test_agregador_quita_duplicados_y_ordena_por_severidad():
    resultados = [
        ResultadoRevisor("seguridad", [hallazgo(30, "critica", "Inyección SQL en consulta")]),
        ResultadoRevisor("rendimiento", [hallazgo(45, "media", "Consulta N+1 en bucle")]),
        ResultadoRevisor("legibilidad", [
            hallazgo(30, "alta", "Inyección SQL en la consulta"),   # duplicado del de seguridad
            hallazgo(30, "baja", "Nombre de variable poco claro"),  # misma línea, otro defecto
            hallazgo(70, "alta", "Excepción silenciada"),
        ]),
    ]
    combinados = Agregador(ClienteGuion()).combinar(resultados)
    assert [h.titulo for h in combinados] == [
        "Inyección SQL en consulta",
        "Excepción silenciada",
        "Consulta N+1 en bucle",
        "Nombre de variable poco claro",
    ]
    assert combinados[0].severidad == "critica"  # sobrevivió el más severo


# ------------------------------------------------------------- flujo completo
def responder_guion(tipo, mensajes, opciones):
    """Contesta según el esquema pedido y el prompt, porque el orden de llegada no es fijo."""
    if tipo == "completar":
        return respuesta_texto("Hay que corregir la inyección SQL antes de fusionar.")
    if opciones["esquema"] is Voto:
        return Voto(bloquear=True, motivo="hay una inyección SQL")
    if "seguridad" in opciones["sistema"]:
        return Hallazgos(hallazgos=[hallazgo(1, "critica", "Inyección SQL")])
    return Hallazgos(hallazgos=[])


def test_flujo_completo_bloquea_y_redacta_el_informe():
    cliente = ClienteGuion(responder=responder_guion)
    informe = asyncio.run(armar(cliente).revisar(CODIGO, nombre="demo.py"))

    assert informe.veredicto.bloquear
    assert informe.veredicto.votos_a_favor == 3
    assert [h.titulo for h in informe.hallazgos] == ["Inyección SQL"]
    assert "**Decisión: BLOQUEAR la fusión** (3 votos a favor de bloquear, 0 en contra)" in informe.markdown
    assert "Hay que corregir la inyección SQL" in informe.markdown
    assert len(cliente.llamadas) == 4 + 3 + 1  # revisores + jueces + redacción
    # Los jueces usan el modelo rápido.
    modelos_jueces = [l.get("modelo") for l in cliente.llamadas if l.get("esquema") is Voto]
    assert modelos_jueces == ["modelo-rapido-de-prueba"] * 3


def test_un_revisor_que_falla_no_tumba_la_revision():
    def responder(tipo, mensajes, opciones):
        if tipo == "estructurado" and "rendimiento" in (opciones.get("sistema") or ""):
            raise RuntimeError("tiempo de espera agotado")
        return responder_guion(tipo, mensajes, opciones)

    cliente = ClienteGuion(responder=responder)
    for en_serie in (False, True):
        informe = asyncio.run(armar(cliente).revisar(CODIGO, en_serie=en_serie))
        fallidos = [r for r in informe.resultados if r.error]
        assert [r.nombre for r in fallidos] == ["rendimiento"]
        assert "| rendimiento | falló: RuntimeError: tiempo de espera agotado |" in informe.markdown
        assert informe.veredicto.bloquear  # el resto de la revisión siguió


# ------------------------------------------------------------ paralelismo real
class ClienteLento:
    """Cliente falso cuyas llamadas tardan 0,2 s cada una, como una API lenta."""

    def __init__(self) -> None:
        self.config = SimpleNamespace(modelo_rapido="rapido")

    async def aestructurado(self, esquema, mensajes, **opciones):
        await asyncio.sleep(0.2)
        return Hallazgos(hallazgos=[])


def test_el_panel_corre_en_paralelo_y_el_serie_no():
    async def medir(en_serie: bool, concurrencia: int) -> float:
        panel = PanelRevisores.estandar(ClienteLento(), concurrencia=concurrencia)
        inicio = time.perf_counter()
        await (panel.revisar_en_serie(CODIGO) if en_serie else panel.revisar(CODIGO))
        return time.perf_counter() - inicio

    assert asyncio.run(medir(en_serie=False, concurrencia=4)) < 0.4   # 4 × 0,2 s a la vez
    assert asyncio.run(medir(en_serie=True, concurrencia=4)) >= 0.8   # 4 × 0,2 s en fila
    assert 0.4 <= asyncio.run(medir(en_serie=False, concurrencia=2)) < 0.6  # el semáforo limita
