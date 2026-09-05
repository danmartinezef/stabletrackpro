from flask import Flask, request, jsonify
from datetime import datetime
import json
import os

app = Flask(__name__)

# Ruta del archivo donde se guardan los timestamps
OFF_FILE = "offs.json"

# Cargar timestamps existentes
def load_offs():
    if os.path.exists(OFF_FILE):
        with open(OFF_FILE, 'r') as f:
            return json.load(f)
    return {}

# Guardar timestamps
def save_offs(offs):
    with open(OFF_FILE, 'w') as f:
        json.dump(offs, f, indent=2)

@app.route('/api/carrera_off', methods=['POST'])
def carrera_off():
    data = request.json
    track = data.get('hipodromo')
    race_number = data.get('numero')
    timestamp = data.get('timestamp')
    off_time = data.get('offTime')

    if not track or not race_number:
        return jsonify({'error': 'Faltan datos'}), 400

    print(f"🔥 CARRERA OFF: {track} - Carrera {race_number} - {off_time}")

    # Guardar en el archivo
    offs = load_offs()
    key = f"{track}_{race_number}"
    offs[key] = {
        'timestamp': timestamp,
        'offTime': off_time,
        'hipodromo': track,
        'numero': race_number
    }
    save_offs(offs)

    return jsonify({'status': 'ok'}), 200

@app.route('/api/offs', methods=['GET'])
def get_offs():
    """Endpoint para que StableTrack Pro consulte los timestamps guardados"""
    return jsonify(load_offs())

@app.route('/api/offs/<track>/<race_number>', methods=['GET'])
def get_off(track, race_number):
    """Consulta específica para una carrera"""
    offs = load_offs()
    key = f"{track}_{race_number}"
    if key in offs:
        return jsonify(offs[key])
    return jsonify({'error': 'No encontrado'}), 404

if __name__ == '__main__':
    print("🚀 Servidor de Off corriendo en http://localhost:5000")
    print("📁 Los timestamps se guardan en offs.json")
    app.run(host='0.0.0.0', port=5000, debug=False)