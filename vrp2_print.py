import socket
import subprocess
import sys
from pathlib import Path
import configparser


# ====== ESC/POS ======
ESC_INIT = b"\x1b@"
ESC_ALIGN_LEFT = b"\x1ba\x00"

def app_dir():
    if getattr(sys,"frozen", False ):
        return Path(sys.executable).resolve().parent
    
    return Path(__file__).resolve().parent 
    
def config_path():
    return app_dir() /  "config.ini" 

def load_config():
    cfg = configparser.ConfigParser()
    cfg_path = config_path()

    #cfg_path = Path(__file__).with_name("config.ini")
    if cfg_path.exists():
        cfg.read(cfg_path, encoding="utf-8")

    # defaulty (fallback)
    printer_ip = cfg.get("printer", "ip", fallback="192.168.98.159")
    printer_port = cfg.getint("printer", "port", fallback=9100)
    gs_comand = cfg.get("ghostscript", "command", fallback="gswin64c")

    dpi = cfg.getint("print", "dpi", fallback=203)
    width_dots = cfg.getint("print", "width_dots", fallback=576)

    width_points = (width_dots / dpi) * 72.0

    return {
        "ip": printer_ip,
        "port": printer_port,
        "gs_comand": gs_comand,
        "dpi": dpi,
        "width_dots": width_dots,
        "width_points": width_points,
    }

def run_ghostscript_pdf_to_pbm(gs_comand: str, pdf: Path, out_pbm: Path, dpi: int, width_points: float) -> None:

    gs_cmd = [
        f"{gs_comand}",
        "-sDEVICE=pbmraw",
        f"-r{dpi}",
        "-dBATCH",
        "-dNOPAUSE",
        "-dSAFER",
        "-dAutoRotatePages=/None",  # KĽÚČOVÉ: zakáže auto-rotáciu
        #2"-dUseCropBox",
        "-dUseTrimBox",
        #3"-dUseMediaBox",
        f"-dDEVICEWIDTHPOINTS={width_points}",
        f"-sOutputFile={out_pbm}",
        str(pdf),
    ]
    subprocess.run(gs_cmd, check=True)

def read_pbm_p4(path: Path) -> tuple[int, int, bytes]:
    """
    Reads PBM P4 (binary) and returns (width_px, height_px, bitmap_bytes).
    pbmraw from Ghostscript produces P4.
    """
    data = path.read_bytes()
    if not data.startswith(b"P4"):
        raise ValueError("PBM musi byt P4 (binary). Skontroluj gs -sDEVICE=pbmraw.")
    i = 2

    def skip_ws_and_comments(idx: int) -> int:
        while idx < len(data):
            c = data[idx]
            if c in b" \t\r\n":
                idx += 1
                continue
            if c == ord("#"):
                while idx < len(data) and data[idx] not in b"\r\n":
                    idx += 1
                continue
            break
        return idx

    i = skip_ws_and_comments(i)
    j = i
    while data[j:j+1].isdigit():
        j += 1
    w = int(data[i:j])

    i = skip_ws_and_comments(j)
    j = i
    while data[j:j+1].isdigit():
        j += 1
    h = int(data[i:j])

    i = data.find(b"\n", j)
    if i == -1:
        raise ValueError("Neplatna PBM hlavicka.")
    i += 1

    row_bytes = (w + 7) // 8
    expected = row_bytes * h
    bitmap = data[i:i+expected]
    if len(bitmap) != expected:
        raise ValueError(f"PBM data nepasuju: ocakavane {expected}, mam {len(bitmap)}.")
    return w, h, bitmap


def pack_raster_escpos(width_px: int, height_px: int, bitmap: bytes) -> bytes:
    width_bytes = (width_px + 7) // 8
    xL = width_bytes & 0xFF
    xH = (width_bytes >> 8) & 0xFF
    yL = height_px & 0xFF
    yH = (height_px >> 8) & 0xFF
    return b"\x1d\x76\x30\x00" + bytes([xL, xH, yL, yH]) + bitmap

def print_pbm_to_printer(pbm_path: Path, printer_ip: str, printer_port: int) -> None:
    w, h, bmp = read_pbm_p4(pbm_path)

    # odstráni zbytočný white space na ZAČIATKU
    h, bmp = trim_top_whitespace(w, h, bmp, min_keep_rows=0)
    #h, bmp = trim_bottom_whitespace(w, h, bmp, min_keep_rows=0)

    stripe_h = 256
    row_bytes = (w + 7) // 8

    with socket.create_connection((printer_ip, printer_port), timeout=15) as sock:
            sock.sendall(ESC_INIT + ESC_ALIGN_LEFT)

            for y in range(0, h, stripe_h):
                chunk_h = min(stripe_h, h - y)
                start = y * row_bytes
                end = (y + chunk_h) * row_bytes
                chunk = bmp[start:end]
                sock.sendall(pack_raster_escpos(w, chunk_h, chunk))

            # posun + strih (ak podporuje)
            sock.sendall(b"\n\n\n" + b"\x1dV\x00")  # GS V 0 (full cut)

def _row_is_empty_pbm_p4(row: bytes, w: int) -> bool:
    """PBM P4: 1=black, 0=white. Ignoruje padding bity v poslednom bajte."""
    if w % 8 == 0:
        return all(b == 0x00 for b in row)

    used = w % 8
    # v PBM P4 sú bity MSB->LSB; použité sú horné 'used' bity
    mask = (0xFF << (8 - used)) & 0xFF

    # všetky plné bajty musia byť 0
    if len(row) > 1 and any(b != 0x00 for b in row[:-1]):
        return False

    # posledný bajt: testujeme len použité bity
    last = row[-1] & mask
    return last == 0x00

def trim_top_whitespace(w: int, h: int, bmp: bytes, min_keep_rows: int = 0) -> tuple[int, bytes]:
    row_bytes = (w + 7) // 8

    first_nonempty = None
    for y in range(h):
        row = bmp[y * row_bytes:(y + 1) * row_bytes]
        if not _row_is_empty_pbm_p4(row, w):
            first_nonempty = y
            break

    if first_nonempty is None:
        new_h = min_keep_rows
        return new_h, bmp[:new_h * row_bytes]

    cut = max(first_nonempty - min_keep_rows, 0)
    new_h = h - cut
    return new_h, bmp[cut * row_bytes:]

def trim_bottom_whitespace(w: int, h: int, bmp: bytes, min_keep_rows: int = 10) -> tuple[int, bytes]:
    row_bytes = (w + 7) // 8

    last_nonempty = None
    for y in range(h - 1, -1, -1):
        row = bmp[y * row_bytes:(y + 1) * row_bytes]
        if not _row_is_empty_pbm_p4(row, w):
            last_nonempty = y
            break

    if last_nonempty is None:
        new_h = min_keep_rows
        return new_h, bmp[:new_h * row_bytes]

    new_h = min(h, max(last_nonempty + 1 + min_keep_rows, min_keep_rows))
    return new_h, bmp[:new_h * row_bytes]


def find_default_pdf() -> Path:
    # 1) ak existuje receipt.pdf v aktuálnom priečinku
    p = Path.cwd() / "receipt.pdf"
    if p.exists():
        return p

    # 2) inak vezmi najnovší PDF v aktuálnom priečinku
    pdfs = sorted(Path.cwd().glob("*.pdf"), key=lambda x: x.stat().st_mtime, reverse=True)
    if pdfs:
        return pdfs[0]

    raise FileNotFoundError("V zložke nie je žiadne PDF (ani receipt.pdf).")


def main():
    try:

        cfg = load_config()

        printer_ip = cfg["ip"]
        printer_port = cfg["port"]
        dpi = cfg["dpi"]
        width_points = cfg["width_points"]
        gs_comand = cfg["gs_comand"]
        
        print(f"APP DIR: {app_dir()}")
        print(f"CONFIG PATH: {config_path()}")
        print(f"Ghostscript command: {gs_comand}")
        print(f"Printer IP: {printer_ip} port: {printer_port}")

        if len(sys.argv) >= 2:
            pdf = Path(sys.argv[1]).expanduser().resolve()
        else:
            pdf = find_default_pdf()

        if not pdf.exists():
            raise FileNotFoundError(f"PDF neexistuje: {pdf}")

        pbm = pdf.with_suffix(".pbm")  # vytvorí receipt.pbm vedľa PDF
        run_ghostscript_pdf_to_pbm(gs_comand,pdf, pbm, dpi, width_points)
        print_pbm_to_printer(pbm, printer_ip, printer_port)

        # voliteľne: zmazať PBM po tlači
        try:
            pbm.unlink(missing_ok=True)
        except Exception:
            pass

    except Exception as e:
        # aby zákazník videl chybu pri dvojkliku
        print(f"CHYBA: {e}")
        input("Stlač Enter...")


if __name__ == "__main__":
    main()
