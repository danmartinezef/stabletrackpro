import sqlite3
conn = sqlite3.connect(r'C:\Users\ASUS\Desktop\stabletrack\stabletrack.db')
cols = [r[1] for r in conn.execute('PRAGMA table_info(hipodromos)').fetchall()]
print('hipodromos columns:', cols)
row = conn.execute("SELECT id, codigo, nombre FROM hipodromos WHERE codigo='LRL'").fetchone()
print('LRL:', row)
