# Trae el respaldo de la base DESDE el servidor hasta este computador.
#
# Desde el 23 oct 2026 el sistema vive en el VPS y este computador es la copia
# de afuera. Danny: "mi pc ahora solo sera la herramienta donde se hizo y un
# respaldo para los archivos originales".
#
# Una copia que vive en el mismo disco que el original no es un respaldo: es el
# mismo archivo dos veces. Si el disco se daña, se pierden los dos.
#
# Se ejecuta solo, todos los dias, por la tarea programada "StableTrack - traer
# respaldo del servidor". Tambien se puede correr a mano.
#
# DESDE EL 21 NOV 2026 (Danny):
#   · Trae TAMBIEN la base de El Burro Majestic (antes solo la de StableTrack).
#   · NO BORRA NADA. "cada 30 dias el sistema me tiene que enviar un mensaje a
#     telegram recordandome que ya puedo borrar lo anterior a 30 dias porque
#     tampoco voy a guardar respaldos eternos". Cada 30 dias manda ese aviso,
#     con cuantas copias tienen mas de 30 dias y cuanto pesan; borrar lo decide el.

$ErrorActionPreference = "Stop"
$Llave   = "C:\Users\valen05\.ssh\stabletrack_key.pem"
$Servidor = "azureuser@3.22.192.168"
# El servidor sale de VPS\servidor.txt (linea 1, usuario@IP): al mudarse a otro
# VPS se cambia ahi y nada mas (ver VPS\mudanza\llevar_servidor.py).
$_srvTxt = Join-Path $PSScriptRoot "servidor.txt"
if (Test-Path $_srvTxt) {
    $_l = (Get-Content $_srvTxt | Where-Object { $_.Trim() } | Select-Object -First 1)
    if ($_l) { $Servidor = $_l.Trim() }
}
$Destino = "C:\Users\valen05\Desktop\stabletrack\respaldos_del_servidor"
$DiasAviso = 30

New-Item -ItemType Directory -Force -Path $Destino | Out-Null
$log = Join-Path $Destino "_traer_respaldo.log"

function Apunta($txt) {
    $linea = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $txt
    Add-Content -Path $log -Value $linea -Encoding utf8
    Write-Output $linea
}

function EnElServidor($cmd) {
    return (& ssh -i $Llave -o StrictHostKeyChecking=no -o ConnectTimeout=30 $Servidor $cmd)
}

$fallo = $false
# 1. StableTrack: el respaldo mas reciente que hizo el servidor.
try {
    $ultimo = (EnElServidor "ls -1t ~/st/respaldos/*.gz 2>/dev/null | head -1")
    $ultimo = "$ultimo".Trim()
    if (-not $ultimo) { throw "el servidor no tiene ningun respaldo de StableTrack" }
    $nombre = Split-Path $ultimo -Leaf
    $local  = Join-Path $Destino $nombre
    if (Test-Path $local) {
        Apunta "StableTrack ya estaba: $nombre"
    } else {
        & scp -i $Llave -o StrictHostKeyChecking=no "${Servidor}:$ultimo" $local
        if (-not (Test-Path $local)) { throw "la copia de StableTrack no llego" }
        Apunta ("StableTrack traido: {0} ({1} MB)" -f $nombre, [math]::Round((Get-Item $local).Length / 1MB, 1))
    }
    # Un .gz truncado pesa y no sirve: se comprueba que se pueda abrir.
    $ok = EnElServidor "gzip -t '$ultimo' && echo BIEN"
    if ("$ok" -notmatch "BIEN") { Apunta "AVISO: el respaldo de StableTrack en el servidor esta corrupto." }
} catch {
    Apunta "FALLO StableTrack: $($_.Exception.Message)"; $fallo = $true
}

# 2. El Burro: copia consistente de su base (sqlite backup, aunque se este usando).
try {
    $hoy = Get-Date -Format "yyyy-MM-dd"
    $nombreB = "elburro_$hoy.db.gz"
    $localB = Join-Path $Destino $nombreB
    if (Test-Path $localB) {
        Apunta "El Burro ya estaba: $nombreB"
    } else {
        $r = EnElServidor "bash ~/st/respaldo_elburro.sh $nombreB"
        if ("$r" -notmatch "BIEN") { throw "no se pudo armar la copia de El Burro en el servidor" }
        & scp -i $Llave -o StrictHostKeyChecking=no "${Servidor}:/tmp/$nombreB" $localB
        EnElServidor "sudo rm -f /tmp/$nombreB" | Out-Null
        if (-not (Test-Path $localB)) { throw "la copia de El Burro no llego" }
        Apunta ("El Burro traido: {0} ({1} MB)" -f $nombreB, [math]::Round((Get-Item $localB).Length / 1MB, 2))
    }
} catch {
    Apunta "FALLO El Burro: $($_.Exception.Message)"; $fallo = $true
}

# 3. Cada 30 dias, el aviso por Telegram (lo manda el servidor, que tiene el bot).
try {
    $marca = Join-Path $Destino "_ultimo_aviso_borrar.txt"
    if (-not (Test-Path $marca)) {
        Set-Content -Path $marca -Value (Get-Date -Format "yyyy-MM-dd") -Encoding ascii
    } else {
        $desde = [datetime]::ParseExact((Get-Content $marca -TotalCount 1).Trim(), "yyyy-MM-dd", $null)
        if (((Get-Date) - $desde).TotalDays -ge $DiasAviso) {
            $viejos = @(Get-ChildItem $Destino -Filter "*.gz" | Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-$DiasAviso) })
            if ($viejos.Count -gt 0) {
                $mb = [math]::Round((($viejos | Measure-Object Length -Sum).Sum) / 1MB, 0)
                $hasta = (Get-Date).AddDays(-$DiasAviso).ToString("dd/MM/yyyy")
                $txt = "🗂️ RESPALDOS: YA PUEDES BORRAR LOS VIEJOS`nEn tu computador hay $($viejos.Count) copias de respaldo de antes del $hasta (mas de 30 dias), que ocupan unos $mb MB. Si quieres, borralas de la carpeta Desktop\stabletrack\respaldos_del_servidor. Las de los ultimos 30 dias dejalas: son las que sirven para volver atras."
                $b64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($txt))
                $r = EnElServidor "~/venv/bin/python ~/st/avisar_b64.py $b64"
                if ("$r" -match "MANDADO") { Apunta "Aviso de borrar mandado ($($viejos.Count) copias, $mb MB)." }
                else { throw "no se pudo mandar el aviso por Telegram" }
            } else {
                Apunta "Pasaron $DiasAviso dias, pero no hay copias de mas de $DiasAviso dias: no se avisa."
            }
            Set-Content -Path $marca -Value (Get-Date -Format "yyyy-MM-dd") -Encoding ascii
        }
    }
} catch {
    Apunta "FALLO aviso: $($_.Exception.Message)"; $fallo = $true
}

$n = (Get-ChildItem $Destino -Filter "*.gz" | Measure-Object).Count
Apunta "Listo. Copias guardadas aqui: $n"
if ($fallo) { exit 1 }
