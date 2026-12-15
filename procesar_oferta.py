"""Convierte los PDF de horarios de la UPIIG en oferta.json para el Armador de Horarios.
Uso:  python procesar_oferta.py 2027-1 "Ingeniería Aeronáutica=aero.pdf" "Ingeniería Farmacéutica=farma.pdf" ...
Requiere:  pip install pdfplumber
Los nombres completos de las materias se guardan en catalogo_nombres.json (código -> nombre).
Solo los códigos NUEVOS se adivinan con materias.js; revisa lo que el script marque como REVISAR y corrígelo en el catálogo."""
import sys, re, json, os, unicodedata, pdfplumber

DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado"]
CATALOGO = "catalogo_nombres.json"
def norm(s): return re.sub(r'[^a-z0-9]', '', unicodedata.normalize('NFD', s.lower()).encode('ascii', 'ignore').decode())
def hora(t): h, m = t.split(':'); return f"{int(h):02d}:{m}"
def espacia(s): return re.sub(r'(?<=[a-záéíóúñ])(?=[A-ZÁÉÍÓÚÑ])', ' ', s).strip()

def cargar_plan(ruta="materias.js"):
    plan, cur = {}, None
    for linea in open(ruta, encoding="utf-8"):
        m = re.match(r'\s*"([^"]+)":\s*\[', linea)
        if m: cur = m.group(1); plan[cur] = []
        m = re.search(r'nombre:\s*"([^"]+)",\s*semestre:\s*"(\d+)°', linea)
        if m and cur: plan[cur].append((m.group(1).strip(), int(m.group(2))))
    return plan

def adivina(abrev, sem, materias):
    a = norm(re.sub(r'(Prá|Prác|Pr)$', '', abrev.strip()))
    cand = [n for n, s in materias if s == sem] or [n for n, s in materias]
    ok = [n for n in cand if (lambda it: all(c in it for c in a))(iter(norm(n)))]
    ok.sort(key=lambda n: (not norm(n).startswith(a[:3]), len(n)))
    return (ok[0] if ok else None), len(ok)

def celdas(pag):
    ejes = sorted({round(r['x0']) for r in pag.rects if abs(r['top'] - 130) < 1 and r['height'] < 25 and r['x0'] > 79}) + [555]
    filas = sorted((r['top'], r['bottom']) for r in pag.rects if abs(r['x0'] - 40) < 1 and abs(r['x1'] - 80) < 1 and r['top'] > 140)
    return ejes, filas

def bloques(txt):
    L = [l.strip().rstrip('\\') for l in txt.split('\n') if l.strip()]
    out = []
    for l in L:
        if re.match(r'[A-Z]\d{3}_\d+_', l): out.append([l])
        elif out: out[-1].append(l)
    return out

def procesa(pdf_path):
    grupos = {}
    with pdfplumber.open(pdf_path) as pdf:
        for pag in pdf.pages:
            m = re.search(r'(?<![A-Za-z0-9])(\d[A-Z]{2}\d)(?![A-Za-z0-9])', pag.extract_text() or '')
            if not m: continue
            gid = m.group(1); ejes, filas = celdas(pag)
            g = grupos.setdefault(gid, {"grupo": gid, "semestre": int(gid[0]), "turno": gid[2], "sesiones": []})
            for (t, b) in filas:
                hs = re.findall(r'\d{1,2}:\d{2}', pag.crop((40, t + 1, 80, b - 1)).extract_text(y_tolerance=1) or '')
                if len(hs) < 2: continue
                for i in range(len(ejes) - 1):
                    txt = pag.crop((ejes[i] + 1, t + 1, ejes[i + 1] - 1, b - 1)).extract_text(y_tolerance=1)
                    for bl in bloques(txt or ''):
                        cod, idc, ab = re.match(r'([A-Z]\d{3})_(\d+)_(.+)', bl[0]).groups(); salon = ''; profs = []
                        for l in bl[1:]:
                            r2 = re.search(r'(Aula .*|Lab\..*)$', l) or re.match(r'(Taller.*|Cub[ií]culo.*|Celda.*)$', l)
                            if r2: salon = r2.group(1).strip(); l = l[:r2.start()].strip()
                            if not l or l.startswith('CandTecnico'): continue
                            pm = re.match(r'(.+?)(\d{5,7})$', l.replace(' ', ''))
                            profs.append({"nombre": espacia(pm.group(1)) if pm else espacia(l), "clave": pm.group(2) if pm else ""})
                        if not salon and not profs: continue
                        g["sesiones"].append({"dia": DIAS[i], "ini": hora(hs[0]), "codigo": cod, "clase": idc, "abrev": ab.strip(),
                                              "practica": ab.strip().endswith(('Prá', 'Prác', 'Pr')), "profesores": profs, "salon": salon})
    return list(grupos.values())

if __name__ == "__main__":
    periodo, pares = sys.argv[1], sys.argv[2:]
    plan = cargar_plan()
    cat = json.load(open(CATALOGO, encoding="utf-8")) if os.path.exists(CATALOGO) else {}
    forms = ""
    if os.path.exists("oferta.json"):
        try: forms = json.load(open("oferta.json", encoding="utf-8")).get("formsUrl", "")
        except Exception: pass
    out = {"periodo": periodo, "formsUrl": forms, "carreras": {}}
    for par in pares:
        carrera, ruta = par.split("=", 1); gr = procesa(ruta); nombres = cat.setdefault(carrera, {})
        sems, abrevs = {}, {}
        for g in gr:
            for s in g["sesiones"]:
                sems[s["codigo"]] = min(sems.get(s["codigo"], 99), g["semestre"])
                if not s["practica"] or s["codigo"] not in abrevs: abrevs[s["codigo"]] = s["abrev"]
        nuevos = []
        for c in sems:
            if c in nombres: continue
            n, k = adivina(abrevs[c], sems[c], plan.get(carrera, []))
            nombres[c] = n or espacia(re.sub(r'(Prá|Prác|Pr)$', '', abrevs[c]))
            nuevos.append((c, abrevs[c], nombres[c], k))
        for g in gr:
            for s in g["sesiones"]: s.pop("abrev")
        out["carreras"][carrera] = {"nombres": {c: nombres[c] for c in sems}, "grupos": gr}
        print(f"\n{carrera}: {len(gr)} grupos, {sum(len(g['sesiones']) for g in gr)} clases, {len(sems)} materias, {len(nuevos)} nombres nuevos")
        for c, ab, n, k in nuevos:
            if k != 1: print(f"  REVISAR {c}  [{ab}] -> {n}   ({k} coincidencias)")
    json.dump(cat, open(CATALOGO, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    json.dump(out, open("oferta.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(',', ':'))
    print("\noferta.json:", os.path.getsize("oferta.json") // 1024, "KB")
