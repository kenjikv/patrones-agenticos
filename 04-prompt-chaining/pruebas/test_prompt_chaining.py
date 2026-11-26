"""Pruebas sin red de la cadena genérica y de la cadena de la reunión."""

from cadena import Cadena, Compuerta, Eslabon, Veredicto
from comun import Traza
from comun.pruebas import ClienteGuion, respuesta_texto
from pasos_reunion import POR_DEFINIR, construir_cadena, un_solo_prompt

TRANSCRIPCION = "Ana: Decidimos lanzar el lunes. Beto: yo preparo el anuncio. Código secreto 4471."

HECHOS = {
    "asunto": "Lanzamiento",
    "asistentes": ["Ana", "Beto"],
    "decisiones": ["Lanzar el lunes"],
    "tareas": [
        {"descripcion": "Preparar el anuncio", "responsable": "Beto", "fecha_limite": "viernes 4"},
        {"descripcion": "Invitar a los clientes", "responsable": None, "fecha_limite": None},
    ],
    "temas_abiertos": [],
    "dudas": ["No está claro qué viernes."],
}

HECHOS_VACIOS = {
    "asunto": "Charla informal",
    "asistentes": ["Ana", "Beto"],
    "decisiones": [],
    "tareas": [],
    "temas_abiertos": [],
    "dudas": [],
}


def traza_muda() -> Traza:
    return Traza(activa=False)


# --------------------------------------------------------------------- #
# Cadena genérica con eslabones falsos
# --------------------------------------------------------------------- #
def test_la_cadena_corre_en_orden_y_pasa_el_contexto():
    orden = []

    def primero(contexto):
        orden.append("primero")
        return contexto["entrada"].upper()

    def segundo(contexto):
        orden.append("segundo")
        return contexto["primero"] + "!"

    cadena = Cadena([Eslabon("primero", primero), Eslabon("segundo", segundo)], traza_muda())
    resultado = cadena.ejecutar("hola")

    assert orden == ["primero", "segundo"]
    assert resultado.completada
    assert resultado.contexto == {"entrada": "hola", "primero": "HOLA", "segundo": "HOLA!"}
    assert [r.nombre for r in resultado.registros] == ["primero", "segundo"]
    assert all(r.segundos >= 0 for r in resultado.registros)


def test_la_compuerta_corta_la_cadena_y_no_corre_lo_que_sigue():
    corridos = []
    cadena = Cadena(
        [
            Eslabon("a", lambda c: corridos.append("a") or 1),
            Compuerta("nunca", lambda c: Veredicto(False, ["ojo"], "no hay datos")),
            Eslabon("b", lambda c: corridos.append("b") or 2),
        ],
        traza_muda(),
    )
    resultado = cadena.ejecutar(None)

    assert corridos == ["a"]
    assert not resultado.completada
    assert resultado.motivo_corte == "no hay datos"
    assert resultado.avisos == ["ojo"]
    assert "b" not in resultado.contexto
    assert [r.tipo for r in resultado.registros] == ["eslabón", "compuerta"]


def test_una_compuerta_que_deja_pasar_acumula_sus_avisos():
    cadena = Cadena(
        [Compuerta("con_avisos", lambda c: Veredicto(True, ["aviso 1", "aviso 2"])),
         Eslabon("final", lambda c: "listo")],
        traza_muda(),
    )
    resultado = cadena.ejecutar(None)

    assert resultado.completada
    assert resultado.avisos == ["aviso 1", "aviso 2"]
    assert resultado.contexto["final"] == "listo"


# --------------------------------------------------------------------- #
# Cadena de la reunión con ClienteGuion
# --------------------------------------------------------------------- #
def test_camino_feliz_de_la_reunion():
    cliente = ClienteGuion([
        HECHOS,
        respuesta_texto("# Minuta de lanzamiento"),
        respuesta_texto("Asunto: Seguimiento del lanzamiento"),
        respuesta_texto("Subject: Launch follow-up. Here is a summary of what we agreed."),
    ])
    resultado = construir_cadena(cliente, "formal", traza_muda()).ejecutar(TRANSCRIPCION)

    assert resultado.completada
    assert resultado.contexto["redactar_minuta"] == "# Minuta de lanzamiento"
    assert resultado.contexto["traducir_correo"].startswith("Subject: Launch follow-up")
    assert [ll["tipo"] for ll in cliente.llamadas] == ["estructurado", "completar", "completar", "completar"]

    extraer, minuta, correo, traduccion = cliente.llamadas
    assert TRANSCRIPCION in extraer["mensajes"]
    # La minuta se redacta SOLO con los hechos: la transcripción no llega a ese eslabón.
    assert "4471" not in minuta["mensajes"]
    assert POR_DEFINIR in minuta["mensajes"]
    assert "# Minuta de lanzamiento" in correo["mensajes"]
    assert "de usted" in correo["mensajes"]
    assert "Asunto: Seguimiento del lanzamiento" in traduccion["mensajes"]
    assert traduccion["modelo"] == cliente.config.modelo_rapido


def test_la_compuerta_avisa_de_lo_que_falta_sin_inventarlo():
    cliente = ClienteGuion([HECHOS, respuesta_texto("m"), respuesta_texto("c"), respuesta_texto("ok")])
    resultado = construir_cadena(cliente, "cercano", traza_muda()).ejecutar(TRANSCRIPCION)

    assert resultado.avisos == [
        f"«Invitar a los clientes»: responsable y fecha límite {POR_DEFINIR}.",
        "Por confirmar: No está claro qué viernes.",
    ]
    # Los hechos guardados no cambian: el vacío sigue siendo None.
    assert resultado.contexto["extraer_hechos"].tareas[1].responsable is None


def test_sin_acuerdos_la_cadena_se_detiene_tras_extraer():
    cliente = ClienteGuion([HECHOS_VACIOS])
    resultado = construir_cadena(cliente, "cercano", traza_muda()).ejecutar("Charla sobre el clima.")

    assert not resultado.completada
    assert "ni tareas" in resultado.motivo_corte
    assert len(cliente.llamadas) == 1
    assert "redactar_minuta" not in resultado.contexto


def test_la_compuerta_final_detecta_una_traduccion_que_sigue_en_espanol():
    cliente = ClienteGuion([
        HECHOS,
        respuesta_texto("# Minuta"),
        respuesta_texto("Asunto: Seguimiento"),
        respuesta_texto("Subject: Seguimiento de la reunión. Les dejo el resumen de lo que acordamos."),
    ])
    resultado = construir_cadena(cliente, "cercano", traza_muda()).ejecutar(TRANSCRIPCION)

    assert not resultado.completada
    assert "sigue en español" in resultado.motivo_corte
    assert resultado.registros[-1].nombre == "traduccion_en_ingles"


def test_un_solo_prompt_hace_una_sola_llamada():
    cliente = ClienteGuion([respuesta_texto("# Todo junto")])
    texto = un_solo_prompt(cliente, TRANSCRIPCION, "cercano")

    assert texto == "# Todo junto"
    assert len(cliente.llamadas) == 1
    assert TRANSCRIPCION in cliente.llamadas[0]["mensajes"]
