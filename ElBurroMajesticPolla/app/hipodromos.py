# -*- coding: utf-8 -*-
"""LOS HIPÓDROMOS DE ESTADOS UNIDOS Y CANADÁ, CON SU HORA.

ESTE ARCHIVO ES LA RAZÓN DE QUE EL BURRO FUNCIONE SOLO.

Antes esta lista se leía de la base de datos del otro sistema. Mientras los
dos vivían en la misma máquina no se notaba; el día que El Burro se mudó a su
servidor, esa base no estaba, la lista salía vacía y entonces NINGÚN hipódromo
pasaba el filtro de «es de allá». El programa leía catorce pistas del día y se
quedaba con cero, sin un solo error en el registro: simplemente no se podía
crear ninguna jornada.

Así que la lista vive aquí, dentro de El Burro, y no depende de nadie.

POR QUÉ LA ZONA Y NO EL PAÍS
----------------------------
Porque el país de esas listas vale «USA» por defecto, y con eso se colaban
Flemington, Eagle Farm y Toowoomba, que son australianas. La zona horaria, en
cambio, está escrita pista por pista: nadie pone Australia/Melbourne por
descuido. Una pista entra si está en esta lista, y punto.

CÓMO SE AÑADE UNA PISTA NUEVA
-----------------------------
A mano, aquí: su código, su nombre y su zona. Si un día aparece un hipódromo
que no está, no se rompe nada —se queda fuera de la lista de elegibles— y se
añade cuando haga falta. Es preferible que falte una pista rara a que se cuele
una de Nueva Zelanda que corre a las tres de la mañana.
"""
from __future__ import annotations

# {código: (nombre, zona horaria)}
DE_ALLA: dict[str, tuple[str, str]] = {
    'AJX': ('Ajax Downs', 'America/Toronto'),
    'ARP': ('Arapahoe Park', 'America/Denver'),
    'ASD': ('Assiniboia Downs', 'America/Winnipeg'),
    'BEL': ('Belmont', 'America/New_York'),
    'BTP': ('Belterra Park', 'America/New_York'),
    'CBY': ('Canterbury Park', 'America/Chicago'),
    'CD': ('Churchill Downs', 'America/New_York'),
    'CHS': ('Harrahs Philadelphia', 'America/New_York'),
    'CMR': ('Camarero', 'America/Puerto_Rico'),
    'CND': ('Century Downs', 'America/Edmonton'),
    'CNL': ('Connell', 'America/New_York'),
    'CNM': ('Century Mile', 'America/Edmonton'),
    'CT': ('Charles Town Races', 'America/New_York'),
    'DED': ('Delta Downs', 'America/Chicago'),
    'DEL': ('Delaware Park', 'America/New_York'),
    'DMR': ('Del Mar', 'America/Los_Angeles'),
    'ELP': ('El Paso', 'America/Denver'),
    'EMD': ('Emerald Downs', 'America/Los_Angeles'),
    'EVD': ('Evangeline Downs', 'America/Chicago'),
    'FAR': ('Far Hills', 'America/New_York'),
    'FL': ('Finger Lakes', 'America/New_York'),
    'FMT': ('Fairmount Park', 'America/Chicago'),
    'GEO': ('Georgian Downs', 'America/Toronto'),
    'GP': ('Gulfstream', 'America/New_York'),
    'GRV': ('Grand River', 'America/Toronto'),
    'HAR': ('Harrington Raceway', 'America/New_York'),
    'HAW': ('Hawthorne Race Course', 'America/Chicago'),
    'HOO': ('Hoosier Park', 'America/Indiana/Indianapolis'),
    'IND': ('Horseshoe Indianapolis', 'America/Indiana/Indianapolis'),
    'KD': ('Kentucky Downs', 'America/New_York'),
    'KEE': ('Keeneland', 'America/New_York'),
    'LAD': ('Louisiana Downs', 'America/Chicago'),
    'LRC': ('Los Alamitos', 'America/Los_Angeles'),
    'LRL': ('Laurel Park', 'America/New_York'),
    'LS': ('Lone Star Park', 'America/Chicago'),
    'MED': ('Meadowlands', 'America/New_York'),
    'MMA': ('The Meadows', 'America/New_York'),
    'MNR': ('Mountaineer Park', 'America/New_York'),
    'MNT': ('Monticello Raceway', 'America/New_York'),
    'MTH': ('Monmouth Park', 'America/New_York'),
    'NFL': ('Northfield Park', 'America/New_York'),
    'OCD': ('Ocean Downs', 'America/New_York'),
    'OGR': ('Oak Grove Racing', 'America/Chicago'),
    'PEN': ('Penn National', 'America/New_York'),
    'PGR': ('Plainridge Park', 'America/New_York'),
    'PID': ('Presque Isle Downs', 'America/New_York'),
    'POC': ('Pocono Downs', 'America/New_York'),
    'PRM': ('Prairie Meadows', 'America/Chicago'),
    'PRX': ('Parx Racing', 'America/New_York'),
    'RET': ('Retama Park', 'America/Chicago'),
    'RNA': ('Running Aces', 'America/Chicago'),
    'SA': ('Santa Anita', 'America/Los_Angeles'),
    'SAR': ('Saratoga', 'America/New_York'),
    'SCI': ('Scioto Downs', 'America/New_York'),
    'SGH': ('Saratoga Harness', 'America/New_York'),
    'TDN': ('Thistledown', 'America/New_York'),
    'TGD': ('Tioga Downs', 'America/New_York'),
    'TIM': ('Timonium', 'America/New_York'),
    'TRV': ('Hippodrome 3R', 'America/Toronto'),
    'VER': ('Vernon Downs', 'America/New_York'),
    'WBS': ('Woodbine Mohawk Park', 'America/Toronto'),
    'WO': ('Woodbine', 'America/Toronto'),
    'YON': ('Yonkers Raceway', 'America/New_York'),
}
