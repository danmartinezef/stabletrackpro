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
POLITICA_VERSION = "2026-10-27"
POLITICA_VIGENTE_DESDE = "27 de octubre de 2026"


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
Mientras use el servicio. Si desinstala el programa de su ÚLTIMO equipo, su
información (tickets, cierres de caja, cajeros, locales y pagos) se guarda 30
días por si vuelve; pasados esos 30 días se borra para siempre. Si dentro de
ese plazo vuelve a activar una caja, no se borra nada.

7. SU AUTORIZACIÓN
Al pulsar «Acepto» usted autoriza de forma previa, expresa e informada el
tratamiento de sus datos para lo que dice esta política. Si usted registra datos
de otras personas (encargados, cajeros), declara que tiene su autorización para
hacerlo. Queda registrado quién aceptó, cuándo y qué versión.
"""


def terminos_texto() -> str:
    """Los términos y condiciones que se aceptan al instalar.

    Danny (27 oct 2026): el instalador tiene que pedir "aceptar los terminos y
    condiciones, poniendoselos por escrito ahi". Hasta hoy solo existia la
    política de datos. Esto lo tiene que revisar un abogado, igual que ella."""
    quien, contacto, _donde = _quien_y_contacto()
    return f"""TÉRMINOS Y CONDICIONES DE USO
StableTrack Pro · vigentes desde el {POLITICA_VIGENTE_DESDE}

1. QUÉ ES STABLETRACK PRO
Un programa para administrar la venta de apuestas de caballos en un local:
vender y cobrar tickets, cuadrar la caja y llevar la cuenta de cada local. Lo
presta {quien}.

2. LICENCIA
Se le permite instalar y usar el programa en los equipos de su negocio que su
proveedor active, mientras el servicio esté vigente. El programa no se vende:
se presta su uso. No está permitido copiarlo para otros negocios, revenderlo,
modificarlo, descompilarlo ni intentar sacar su código.

3. ACTIVACIÓN Y CUENTAS
Cada equipo se activa con un código que entrega su proveedor. Usted responde
por lo que se haga con sus usuarios y contraseñas, y por mantenerlas en
secreto. Si sospecha que alguien más las conoce, cámbielas y avise.

4. EL SERVICIO Y SU PAGO
El uso del programa genera una comisión sobre lo apostado, según lo pactado
con su proveedor. Si el pago se atrasa, el servicio se puede suspender: las
cajas dejan de vender hasta ponerse al día.

5. RESULTADOS Y DIVIDENDOS
Los resultados, dividendos, retiros y horarios llegan de fuentes de
información externas. Se hace todo lo posible para que sean correctos y
lleguen a tiempo, pero pueden demorarse o tener errores. Ante una duda sobre
un resultado, se paga lo que diga el resultado oficial de la carrera.

6. SU RESPONSABILIDAD
Usted es el responsable de su negocio: de cumplir las leyes y los permisos que
correspondan donde opera, de lo que vende y paga, y del dinero de su caja. El
programa es una herramienta: no es el que acepta las apuestas.

7. FUNCIONAMIENTO Y LÍMITES
El programa necesita internet; sin conexión sigue vendiendo un tiempo y luego
se detiene. Se entrega tal como está. No se responde por pérdidas causadas por
cortes de internet, fallas del equipo o de la impresora, ni por un uso distinto
al indicado.

8. ACTUALIZACIONES
El programa se actualiza solo, sin pedirle nada, para corregir errores y
mejorar. Algunas funciones pueden cambiar.

9. SI DESINSTALA
Si desinstala el programa de su último equipo, su información en el servidor se
guarda 30 días por si vuelve, y después se borra para siempre: tickets, cierres
de caja, cajeros, locales y pagos. Si dentro de esos 30 días vuelve a activar
una caja, se conserva todo.

10. DATOS PERSONALES
Se tratan como dice la Política de Tratamiento de Datos Personales, que viene
a continuación y que usted también acepta.

11. CONTACTO
Para cualquier asunto sobre estos términos: {contacto}.
"""


TUTORIAL_INSTALACION = """INSTALAR STABLETRACK PRO

Se instala como cualquier programa, con el archivo «Instalar StableTrack Pro».

  1. Consiga el instalador:
     · DESDE LA PÁGINA: en el computador de la caja abra la página que le dio
       su proveedor y pulse «Descargar para Windows».
     · CON EL PENDRIVE: está en la carpeta  StableTrackPro Instalador.
  2. Ábralo (doble clic). Windows va a mostrar un aviso azul, «Windows protegió
     su PC». Pulse «Más información» y luego «Ejecutar de todas formas».

     ¿POR QUÉ SALE ESE AVISO? Windows lo muestra con todo programa que no trae
     una «firma digital» comprada a una empresa certificadora. No quiere decir
     que el programa tenga un virus: quiere decir que Windows todavía no lo
     conoce. Es normal en programas nuevos o de empresas pequeñas. Instálelo
     solamente si lo bajó de la página de su proveedor o se lo entregó él en
     un pendrive.
  3. Lea los términos y condiciones y la política de datos, marque «Acepto» y
     pulse «Instalar». Al terminar queda el icono de StableTrack Pro en el
     escritorio y en el menú Inicio. (Del pendrive se puede instalar directo:
     el programa queda en el computador, no en el pendrive.)

DESPUÉS DE INSTALAR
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


PRIMEROS_PASOS = """LO PRIMERO QUE HAY QUE HACER (EL DUEÑO)

1. ACTIVE LA PRIMERA CAJA
   En el computador del local abra StableTrack Pro y pulse «¿Primera vez?
   Activa con tu código». Escriba el código de ese local, que le dio su
   proveedor. Acepte la política de datos y ponga en «Mi Cuenta» su usuario y
   su contraseña de dueño.

2. CUÁNTOS EQUIPOS PUEDE TENER CADA LOCAL
   Cada local tiene su propio código, y ese código deja activar un número de
   computadores (cajas): el que pactó con su proveedor. Lo ve en su panel, en
   el local, en «Código». Para otra caja del mismo local: instale el programa
   en ese computador y actívelo con el MISMO código del local. Si ya están
   todos los equipos usados y activa uno más, el que lleva más tiempo sin
   usarse deja de funcionar. Si necesita más cajas, pídaselas a su proveedor.

3. CREE LOS CAJEROS
   En su panel: «Cajeros» → «＋ Agregar cajero». A cada persona que atiende
   la caja, su propio usuario y su contraseña: así cada ticket y cada cierre
   de caja dicen quién los hizo. Un cajero puede tener la caja abierta en UN
   solo computador a la vez: si entra en otro, el primero se cierra. Lo
   normal es un cajero por cada persona, y tantas cajas como equipos tenga
   permitidos el local.

4. DIGA CÓMO VENDE CADA LOCAL
   En «Configuración»: el incentivo al jugador, las horas que tiene para
   cobrar, el mínimo de caballos para suspender, el límite por apuesta y los
   topes. En «Hipódromos»: cuáles se venden. Llega a las cajas en menos de un
   minuto.

CÓMO SE PAGA EL SERVICIO

  · EL PORCENTAJE. El servicio cobra un porcentaje de lo que se apuesta en
    cada local: el que pactó con su proveedor (por ejemplo 0,55 %). Cada local
    puede tener el suyo. Se cuenta sobre todos los tickets vendidos: ANULAR un
    ticket NO baja la comisión, porque la venta ya se hizo. Si un ticket se
    ELIMINA (lo aprueba su proveedor), sí sale de la cuenta.
  · LA SEMANA. La cuenta va de lunes a domingo. El lunes se paga la semana
    anterior a su encargado (el Admin que lo atiende), y se cuadra con él lo
    que dice el programa. Si su proveedor le indicó otro día, vale ese.
  · CUÁNTO DEBE. Lo ve en el «Resumen», en vivo, local por local.
  · CUANDO PAGUE, repórtelo en el «Resumen» → «Reportar pago a StableTrack»
    (puede pagar todos los locales o uno solo, y cada uno por un medio
    distinto). Queda PENDIENTE hasta que su encargado confirme que el dinero
    llegó: ahí baja la deuda.
  · SI PAGA DE MÁS, el sobrante le queda A FAVOR para la semana siguiente.
  · SI NO SE PAGA, el servicio se puede suspender: las cajas dejan de vender
    hasta ponerse al día.

SI DESINSTALA
  Se desinstala desde Windows: Configuración → Aplicaciones → StableTrack Pro →
  Desinstalar. Si era el ÚLTIMO equipo de su negocio, su información en el
  servidor se guarda 30 días por si vuelve, y después se borra para siempre.
  Si dentro de esos 30 días instala y activa una caja otra vez, no se pierde
  nada.
"""


# EL MINITUTORIAL DEL PENDRIVE. Danny (29 oct 2026): "necesito que vuelvas a
# crear o modificar la carpeta que voy a guardar en un pendrive con un
# minitutorial y demas documentos para instalar manualmente segun yo considere".
#
# La guia completa son ocho paginas y esta bien que lo sean: resuelve dudas. Pero
# a quien le entregan un pendrive en el mostrador no va a leer ocho paginas, y si
# no lee nada se queda trabado en el aviso azul de Windows o sin activar el
# equipo. Esto es UNA hoja con lo minimo para dejarlo andando, y cada paso dice
# donde esta el detalle.
#
# No repite el texto de la guia a proposito: si se dijeran las cosas dos veces,
# el dia que cambie un paso quedaria una de las dos mintiendo.
MINITUTORIAL = """STABLETRACK PRO - EMPIEZA AQUI

Cuatro pasos. No tarda ni cinco minutos.
El detalle de todo esta en  «2 - LEEME - Como instalar y primeros pasos».


PASO 1 - INSTALAR
  Doble clic en  «Instalar StableTrack Pro».

  Windows va a mostrar un aviso azul que dice «Windows protegio su PC».
  Es NORMAL y no quiere decir que haya un virus: Windows avisa de todo
  programa que no trae una firma digital comprada. Pulse
  «Mas informacion»  y luego  «Ejecutar de todas formas».

  Acepte los terminos y pulse Instalar. Queda el icono en el escritorio.


PASO 2 - ACTIVAR ESTE EQUIPO
  Abra el programa y pulse  «¿Primera vez? Activa con tu codigo».
  Escriba el CODIGO DE ACTIVACION que le dieron.

  Con eso el equipo queda configurado solo. No hay que escribir ninguna
  direccion de servidor ni ninguna contrasena de internet.

  OJO: cada local tiene SU codigo. Si va a instalar una segunda caja del
  mismo negocio, use el codigo de ESE local.


PASO 3 - SU USUARIO Y SU CONTRASENA
  Entra directo a «Mi Cuenta». Ponga ahi su usuario y su contrasena,
  y guarde. Esa contrasena es SUYA: no la sabe nadie mas, y es la que le
  van a pedir para cerrar carreras o confirmar pagos.


PASO 4 - DEJAR LA CAJA LISTA PARA VENDER
  · Conecte la impresora de tickets ANTES de abrir la caja. Sin impresora
    el programa no emite: un ticket que no se imprime no existe.
  · Cree sus locales y sus cajeros desde «MIS LOCALES».
  · Cada cajero entra con su propio usuario, en su propia caja.


SI ALGO NO SALE
  · «El codigo no sirve»  -> confirme que es el del local correcto y que el
    computador tiene internet.
  · No aparece ningun hipodromo  -> revise el internet; el programa los trae
    del servidor.
  · Cualquier otra cosa  -> escriba a su proveedor por Telegram desde el
    propio programa: «Soporte».

QUE HACE FALTA
  Windows 10 o mas nuevo, internet, y una impresora de tickets por caja.
  Sin internet el programa sigue vendiendo un tiempo, pero hay que volver a
  conectarlo: pasados unos dias deja de emitir.
"""


def minitutorial() -> str:
    """La hoja de «empieza aqui» del pendrive. Ver MINITUTORIAL."""
    return MINITUTORIAL


def guia_completa() -> str:
    """El documento entero: cómo instalar, lo primero que hay que hacer y cómo se
    usa. Es lo que muestra «Cómo instalar y usar» en la ventana de entrada y lo
    que va escrito en el zip y en el pendrive: un solo texto en todos lados."""
    return TUTORIAL_INSTALACION + "\n\n" + PRIMEROS_PASOS + "\n\n" + TUTORIAL_USO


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

CAMBIAR EL TIPO DE APUESTA CON EL TECLADO
  Cada tipo tiene su tecla F (la que dice su botón) y también Ctrl + número:

     F1   o  Ctrl + 1            Ganador
     F2   o  Ctrl + 2            Place
     F3   o  Ctrl + 3            Show
     F4   o  Ctrl + 4            Exacta
     F5   o  Ctrl + 5            Trifecta
     F6   o  Ctrl + 6            Superfecta
     F7   o  Ctrl + 7            Daily Double
     F8   o  Ctrl + 8            Pick 3
     F9   o  Ctrl + 9            Pick 4
     F10  o  Ctrl + Shift + 1    Pick 5
     F11  o  Ctrl + Shift + 2    Pick 6

  En muchos portátiles las teclas F suben el volumen o el brillo y para que
  funcionen hay que apretar también Fn. Ctrl + número funciona en cualquier
  teclado sin nada más.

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
