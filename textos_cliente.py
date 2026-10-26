# -*- coding: utf-8 -*-
"""Los textos que lee el cliente: la politica de datos y el tutorial.

UN SOLO SITIO. La ventana de entrada los muestra, y empaquetar.py los copia
como documentos dentro del zip y en la carpeta del pendrive. Si estuvieran
escritos en tres sitios, tarde o temprano dirian cosas distintas.

Danny (26 oct 2026): "agregues un documento de trato de informacion personal
donde la persona acepta" y "una especie de tutorial de instalacion y uso de
como se pone y se cambia la informacion y todo, eso debe estar en la ventana de
login NO en la pagina web".

EL RESPONSABLE de abajo lo dio Danny (26 oct 2026): "StableTrack Pro, sin
numero de nit o cedula, bogota colombia, sin correo y sin numero de telefono por
ahora pero si lo pondremos luego". Lo que este vacio NO sale en la politica, y
mientras no haya correo ni telefono el contacto es «Soporte» dentro del
programa. Cuando lleguen, se ponen aqui y se cambia POLITICA_VERSION.
"""

# ── QUIEN RESPONDE POR LOS DATOS ─────────────────────────────────────────────
RESPONSABLE = {
    "nombre": "StableTrack Pro",
    "documento": "",
    "ciudad": "Bogotá, Colombia",
    "correo": "",
    "telefono": "",
}

# Cambiar este numero hace que todos vuelvan a aceptar la politica la proxima vez
# que entren: hay que hacerlo cada vez que el texto cambie en algo de fondo.
POLITICA_VERSION = "2026-10-26.2"
POLITICA_VIGENTE_DESDE = "26 de octubre de 2026"


def _quien_y_contacto():
    r = RESPONSABLE
    quien = r["nombre"] + (" (%s)" % r["documento"] if r["documento"] else "")
    if r["ciudad"]:
        quien += ", " + r["ciudad"]
    medios = [m for m in (r["correo"], r["telefono"]) if m]
    contacto = (" · ".join(medios) + ", o por «Soporte» dentro del programa"
                if medios else "por «Soporte» dentro del programa")
    donde = (("escriba a %s o por «Soporte» dentro del programa" % r["correo"])
             if r["correo"] else "escriba por «Soporte» dentro del programa")
    return quien, contacto, donde


def politica_texto() -> str:
    quien, contacto, donde = _quien_y_contacto()
    return f"""POLÍTICA DE TRATAMIENTO DE DATOS PERSONALES
StableTrack Pro · vigente desde el {POLITICA_VIGENTE_DESDE}

1. QUIÉN ES EL RESPONSABLE
{quien}.
Contacto para todo lo relacionado con sus datos: {contacto}.

2. QUÉ DATOS SE RECOGEN
· Del dueño del negocio: nombre y apellido, usuario, teléfono o contacto, correo,
  país, nombre del negocio, y si lo conecta, su chat de Telegram.
· De cada local: nombre, dirección, ciudad, encargado, teléfono y correo.
· De cada cajero: nombre y usuario de acceso.
· De los equipos donde se instala el programa: un identificador del equipo, su
  nombre y la dirección de internet desde donde se activa.
· De la operación: los tickets que se venden, cobran o anulan, los cierres de
  caja y los pagos de la comisión.
Las contraseñas NO se guardan: se guarda solo una huella cifrada, de la que no
se puede sacar la contraseña. El programa no pide datos de los apostadores.

3. PARA QUÉ SE USAN
· Hacer funcionar el programa: dejar entrar a cada persona, vender y pagar
  tickets, cuadrar la caja y llevar la cuenta de cada local.
· Calcular y cobrar la comisión del servicio.
· Mandarle al dueño los avisos que él pidió (por ejemplo por Telegram).
· Dar soporte cuando algo falla.
No se venden, no se alquilan y no se entregan a terceros para publicidad.

4. DÓNDE SE GUARDAN Y QUIÉN LOS VE
Se guardan en un servidor central protegido, al que se llega solo por una
conexión cifrada (HTTPS). Cada persona ve únicamente lo que le corresponde: un
dueño ve lo suyo, un administrador solo los negocios que atiende, y cada caja
solo puede hablar por su propio negocio. El personal de StableTrack accede
únicamente para dar el servicio y el soporte.

5. SUS DERECHOS
Como titular de los datos usted puede, en cualquier momento:
· Conocer qué datos suyos se tienen.
· Actualizarlos y corregirlos (casi todos los puede cambiar usted mismo en
  «Mi Cuenta»; los demás, pidiéndolo).
· Pedir que se borren, o revocar esta autorización, cuando no haya una
  obligación legal o contractual de conservarlos.
· Pedir prueba de que dio esta autorización.
· Quejarse ante la Superintendencia de Industria y Comercio.
Para ejercerlos {donde}. Se responde en un máximo de 10 días
hábiles a las consultas y de 15 días hábiles a los reclamos.

6. CUÁNTO TIEMPO
Mientras use el servicio, y después el tiempo que exijan las normas contables
y tributarias para los registros de la operación.

7. SU AUTORIZACIÓN
Al pulsar «Acepto» usted autoriza de forma previa, expresa e informada el
tratamiento de sus datos para lo que dice esta política. Si usted registra datos
de otras personas (encargados, cajeros), declara que tiene su autorización para
hacerlo. Queda registrado quién aceptó, cuándo y qué versión.
"""


TUTORIAL_INSTALACION = """INSTALAR STABLETRACK PRO

Hay dos formas. Las dos dejan lo mismo.

A) DESDE LA PÁGINA
  1. En el computador de la caja abra la página que le dio su proveedor y pulse
     «Descargar para Windows».
  2. Descomprima el archivo .zip (clic derecho → «Extraer todo») en una carpeta
     fija, por ejemplo  C:\\StableTrackPro

B) CON EL PENDRIVE
  1. Copie la carpeta  StableTrackPro Instalador  del pendrive al computador,
     por ejemplo a  C:\\
  2. NO lo abra desde el pendrive: el programa guarda sus datos en su propia
     carpeta, y si el pendrive se saca se queda sin ellos.

DESPUÉS, EN LOS DOS CASOS
  3. Abra  StableTrackPro.exe  (doble clic). Si Windows avisa que no conoce el
     programa: «Más información» → «Ejecutar de todas formas».
  4. En la ventana de entrada pulse  «¿Primera vez? Activa con tu código»  y
     escriba el CÓDIGO DE ACTIVACIÓN que le dio su proveedor. Con eso el equipo
     queda configurado solo: no hay que escribir ninguna dirección ni ninguna
     contraseña de servidor.
  5. Lea y acepte la política de datos personales.
  6. Entra directo a «Mi Cuenta»: ponga ahí su usuario y su contraseña.

QUÉ HACE FALTA
  · Windows 10 o más nuevo, e internet.
  · Una impresora de tickets en cada caja.
  · Sin internet el programa sigue vendiendo un tiempo, pero hay que volver a
    conectarlo: pasados unos días deja de emitir.

PARA OTRA CAJA DEL MISMO NEGOCIO
  Se repiten los mismos pasos en el otro computador, con el código del local
  donde va esa caja (cada local tiene el suyo, lo ve el dueño en «Código»).
"""


TUTORIAL_USO = """CÓMO SE USA

══ SI USTED ES EL DUEÑO ══

ENTRAR
  Escriba su usuario y su contraseña. Si la olvidó: «¿Olvidaste tu contraseña?»
  → «Entrar con mi código» (el de activación), o pida un código por Telegram.

SUS DATOS Y SU CONTRASEÑA — «Mi Cuenta»
  · Cambie ahí su usuario, su contacto, su teléfono y su correo, y pulse Guardar.
  · «Cambiar contraseña»: ponga la actual, la nueva dos veces, y confirme.
  · El nombre del negocio y su porcentaje los cambia su proveedor.

SUS LOCALES — «MIS LOCALES»
  · Elija el local arriba: lo que cambie a continuación vale para ESE local.
  · Puede corregir su nombre, dirección, encargado, teléfono y correo.

SUS CAJEROS — «Cajeros»
  · «＋ Agregar cajero»: nombre, usuario con el que entrará y contraseña.
  · Desde la misma lista se cambia el nombre, se le pone una contraseña nueva,
    se desactiva o se borra. Un cajero nuevo puede entrar a vender en menos de
    un minuto en todas las cajas del local.

CÓMO VENDE CADA LOCAL — «Configuración»
  · Incentivo al jugador, horas que tiene para cobrar, mínimo de caballos para
    suspender una carrera, límite por apuesta y topes de pool.
  · «Hipódromos»: cuáles se venden, en general o para un cajero en particular.
  · Lo que cambie aquí llega a las cajas en menos de un minuto.

LAS CARRERAS — «Cerrar carrera»
  · Puede cerrar o suspender una carrera en un local o en todos los suyos.
    Suspender devuelve el dinero de los tickets de esa carrera.

LOS TICKETS — «Historial»
  · Busque un ticket y ábralo: puede cobrarlo, anularlo o pedir que se elimine
    (eso lo aprueba su proveedor).

LA CAJA — «Ver cierres»
  · Ahí están los cierres que hace cada cajero, con lo que contó y la diferencia.

AVISOS POR TELEGRAM — «Alertas»
  · Conecte su Telegram y elija qué avisos quiere recibir.

PAGAR EL SERVICIO
  · En el resumen ve lo que debe. Cuando pague, repórtelo ahí mismo: su
    proveedor lo confirma.

AYUDA — «Soporte» y «Ayuda»
  · Escríbale a su proveedor desde «Soporte».

══ SI USTED ES CAJERO ══

ENTRAR
  Su usuario y su contraseña. Si la olvidó: «¿Olvidaste tu contraseña?» →
  «Soy CAJERO»: le llega un aviso a su dueño para que se la cambie.

VENDER
  Elija el hipódromo, la carrera, el tipo de apuesta y los caballos, escriba el
  monto y emita. El ticket sale impreso con su código y su PIN.
  Una carrera cerrada no deja vender: aparece en gris.

COBRAR UN TICKET — «COBRAR TICKET»
  Escriba el código o el PIN. El programa dice si ganó, cuánto pagar, o si hay
  que devolver el dinero (carrera suspendida o caballo retirado).

ANULAR — «ANULAR TICKET»
  Solo dentro de los minutos que permita su dueño, y antes de que la carrera
  cierre.

CERRAR LA CAJA — «CIERRE DE CAJA»
  Al terminar el turno cuente el dinero, escriba lo que contó y confirme. Si no
  cuadra, escriba en la nota qué pasó: le llega a su dueño.

══ SI ALGO NO FUNCIONA ══
  · Revise que el equipo tenga internet.
  · Cierre el programa y vuelva a abrirlo.
  · Escríbale a su proveedor: dígale qué hacía y qué mensaje salió.
"""
