# Epson TM-T20II & VRP2 tlac z PDF

## Preco [EPSON Advanced Printer Driver 5 for TM-T20II](https://download-center.epson.com/softwares/?device_id=TM-T20II&os=WIN1164&language=en&region=SK) nefunguje

APD 5 driver nie je určený na tlač PDF, je navrhnutý pre ESC/POS príkazy z pokladničných aplikácií, nie pre stránkovú grafickú tlač.

APD 5 sa snaží aby sa POS tlačiareň spravala ako klasicka stránkova tlačiareň, čo je technicky nesprávne (nesprávna orientácia, nesprávna mierka a okraje, rozmazaný text)

## Riesenie

Obísť driver a tlačiť natívne cez ESC/POS raster (PDF → bitmapa 203 DPI → ESC/POS).

### Nastavenie

- VRP2 nastavit tlac na: blocek **80mm bez okrajov**
- Na zariadeni
  - naisntalovat `GhostXPS 10.06.0 for Windows (64/32 bit) AGPL` (neobsahuje escpos driver)
  - nastavit env PATH na `C:\Program Files\gs\gs10.06.0\bin`
  - test ci je dostupny `gswin64c --version` / `gswin32c --version`
  - nastavit config.ini (spravna IP adresa, port, verzia ghostscript)

### Pouzitie

V zlozke kde je `vrp2_print.exe` musi byt aj `config.ini` a pdf subor ktory sa ma tlacit, potom staci dvojklikom na vrp2_print.exe spustit tlac.

### Development

- Musi byt dostupny python 3.9+ (3.13 tested)
  `python --version`
- nainstalovany pyinstaller
  `pip install pyinstaller`
- kompilacia
  `pyinstaller --onefile --console vrp2_print.py`
