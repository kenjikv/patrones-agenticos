"""Pruebas sin red: el intérprete de verdad (proceso hijo real) y el bucle con ClienteGuion."""

import pytest

from agente_codeact import AgenteCodeAct
from comun import Traza
from comun.pruebas import ClienteGuion, respuesta_herramienta, respuesta_texto
from interprete import Interprete


@pytest.fixture
def interprete(tmp_path):
    """Un intérprete real con carpeta de trabajo temporal."""
    with Interprete(tmp_path, tiempo_limite=10) as sesion:
        yield sesion


# ---------------------------------------------------------------------- #
# Intérprete
# ---------------------------------------------------------------------- #
def test_las_variables_persisten_entre_ejecuciones(interprete):
    assert interprete.ejecutar("x = 41").ok
    resultado = interprete.ejecutar("print(x + 1)")
    assert resultado.ok
    assert resultado.salida.strip() == "42"


def test_muestra_el_valor_de_la_ultima_expresion(interprete):
    assert interprete.ejecutar("a = 2\na * 21").salida.strip() == "42"


def test_las_ayudas_ya_estan_cargadas(interprete):
    resultado = interprete.ejecutar("df = cargar_ventas()\nprint(len(df), df['fecha'].dt.year.unique())")
    assert resultado.ok, resultado.error
    assert int(resultado.salida.split()[0]) > 1000


def test_captura_la_excepcion_con_traceback_y_la_sesion_sigue_viva(interprete):
    interprete.ejecutar("y = 5")
    resultado = interprete.ejecutar("z = 1\nz / 0")
    assert not resultado.ok
    assert "ZeroDivisionError" in resultado.error
    assert "z / 0" in resultado.error  # la línea culpable aparece en el traceback
    assert interprete.ejecutar("print(y)").salida.strip() == "5"


def test_captura_errores_de_sintaxis(interprete):
    resultado = interprete.ejecutar("def f(:\n    pass")
    assert "SyntaxError" in resultado.error


def test_tiempo_limite_reinicia_y_pierde_el_estado(tmp_path):
    with Interprete(tmp_path, tiempo_limite=1) as sesion:
        sesion.ejecutar("dato = 'antes'")
        lento = sesion.ejecutar("import time\ntime.sleep(5)")
        assert lento.reiniciado
        assert "TimeoutError" in lento.error and "perdieron" in lento.error
        despues = sesion.ejecutar("print('dato' in globals())")
        assert despues.salida.strip() == "False"


def test_un_exit_no_mata_la_sesion(interprete):
    interprete.ejecutar("w = 7")
    assert "SystemExit" in interprete.ejecutar("exit()").error
    assert interprete.ejecutar("print(w)").salida.strip() == "7"


def test_guardar_grafico_escribe_en_la_carpeta_de_trabajo(interprete, tmp_path):
    resultado = interprete.ejecutar("plt.bar(['a', 'b'], [1, 2])\nguardar_grafico('barras')")
    assert resultado.ok, resultado.error
    assert (tmp_path / "barras.png").exists()


def test_recorta_salidas_largas(interprete):
    resultado = interprete.ejecutar("print('a' * 20000)")
    assert len(resultado.salida) < 4200
    assert "caracteres omitidos" in resultado.salida


# ---------------------------------------------------------------------- #
# Bucle del agente
# ---------------------------------------------------------------------- #
def test_el_bucle_encadena_acciones_con_estado_y_responde(interprete):
    cliente = ClienteGuion([
        respuesta_herramienta("ejecutar_python", {"codigo": "total = 2 + 2\nprint(total)"}, "t1"),
        respuesta_herramienta("ejecutar_python", {"codigo": "print(total * 10)"}, "t2"),
        respuesta_texto("El total es 40."),
    ])
    agente = AgenteCodeAct(cliente, interprete, Traza(activa=False))

    assert agente.resolver("¿Cuánto da?") == "El total es 40."
    assert [r.salida.strip() for _, r in agente.acciones] == ["4", "40"]

    # El historial: user, assistant, user(tool_result), assistant, user(tool_result), assistant.
    mensajes = cliente.llamadas[-1]["mensajes"]
    ultimo_resultado = mensajes[4]["content"][0]
    assert ultimo_resultado["tool_use_id"] == "t2"
    assert ultimo_resultado["content"] == "40"
    assert "is_error" not in ultimo_resultado
    assert cliente.llamadas[0]["herramientas"][0]["name"] == "ejecutar_python"


def test_un_traceback_vuelve_al_modelo_como_error_y_puede_corregir(interprete):
    cliente = ClienteGuion([
        respuesta_herramienta("ejecutar_python", {"codigo": "print(no_existe)"}, "t1"),
        respuesta_herramienta("ejecutar_python", {"codigo": "no_existe = 3\nprint(no_existe)"}, "t2"),
        respuesta_texto("Listo: 3."),
    ])
    agente = AgenteCodeAct(cliente, interprete, Traza(activa=False))

    assert agente.resolver("Prueba") == "Listo: 3."
    mensajes = cliente.llamadas[-1]["mensajes"]
    primer_resultado = mensajes[2]["content"][0]
    assert primer_resultado["is_error"] is True
    assert "NameError" in primer_resultado["content"]


def test_el_tope_de_pasos_detiene_el_bucle(interprete):
    accion = respuesta_herramienta("ejecutar_python", {"codigo": "print('otra vez')"})
    cliente = ClienteGuion([accion, accion, accion])
    agente = AgenteCodeAct(cliente, interprete, Traza(activa=False), max_pasos=2)

    respuesta = agente.resolver("Nunca termines")
    assert "tope de 2 pasos" in respuesta
    assert len(agente.acciones) == 2
