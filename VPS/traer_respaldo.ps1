# Trae el respaldo de la base DESDE el servidor hasta este computador.
#
# Desde el 23 oct 2026 el sistema vive en el VPS y este computador es la copia
# de afuera. Danny: "mi pc ahora solo sera la herramienta donde se hizo y un
# respaldo para los archivos originales".
#
# Eso cierra un aviso que llevaba semanas abierto en la pantalla de salud:
# "N copias, pero NINGUNA sale de este disco". Una copia que vive en el mismo
# disco que el original no es un respaldo: es el mismo archivo dos veces. Si el
# disco se daña, se pierden los dos.
#
# Se ejecuta solo, todos los dias, por la tarea programada "StableTrack - traer
# respaldo del servidor". Tambien se puede correr a mano.

$ErrorActionPreference = "Stop"
$Llave   = "C:\Users\valen05\.ssh\stabletrack_key.pem"
$Servidor = "azureuser@20.55.34.81"
$Destino = "C:\Users\valen05\Desktop\stabletrack\respaldos_del_servidor"
$Guardar = 14          # cuantos dias de copias se conservan aqui

New-Item -ItemType Directory -Force -Path $Destino | Out-Null
$log = Join-Path $Destino "_traer_respaldo.log"

function Apunta($txt) {
    $linea = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $txt
    Add-Content -Path $log -Value $linea -Encoding utf8
    Write-Output $linea
}

try {
    # El mas reciente que tenga el servidor.
    $ultimo = (& ssh -i $Llave -o StrictHostKeyChecking=no -o ConnectTimeout=30 `
                 $Servidor "ls -1t ~/st/respaldos/*.gz 2>/dev/null | head -1").Trim()
    if (-not $ultimo) { Apunta "El servidor no tiene ningun respaldo todavia."; exit 1 }

    $nombre = Split-Path $ultimo -Leaf
    $local  = Join-Path $Destino $nombre

    if (Test-Path $local) {
        Apunta "Ya estaba: $nombre"
    } else {
        & scp -i $Llave -o StrictHostKeyChecking=no "${Servidor}:$ultimo" $local
        if (-not (Test-Path $local)) { throw "la copia no llego" }
        $mb = [math]::Round((Get-Item $local).Length / 1MB, 1)
        Apunta "Traido: $nombre ($mb MB)"
    }

    # NO BASTA CON QUE EL ARCHIVO EXISTA. Un .gz truncado pesa y no sirve; se
    # comprueba que se pueda abrir, que es lo unico que prueba que vale.
    $ok = & ssh -i $Llave -o StrictHostKeyChecking=no $Servidor "gzip -t '$ultimo' && echo BIEN"
    if ($ok -notmatch "BIEN") { Apunta "AVISO: el respaldo del servidor esta corrupto." }

    # Limpieza: se dejan los ultimos N.
    $viejos = Get-ChildItem $Destino -Filter "*.gz" | Sort-Object LastWriteTime -Descending | Select-Object -Skip $Guardar
    foreach ($v in $viejos) { Remove-Item $v.FullName -Force; Apunta "Borrado por viejo: $($v.Name)" }

    $n = (Get-ChildItem $Destino -Filter "*.gz" | Measure-Object).Count
    Apunta "Listo. Copias guardadas aqui: $n"
} catch {
    Apunta "FALLO: $($_.Exception.Message)"
    exit 1
}
