import os
import re
import copy
import queue
import shutil
import tempfile
import threading
import subprocess
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

try:
    import graphviz
    HAS_GRAPHVIZ = True
except ImportError:
    HAS_GRAPHVIZ = False

try:
    import speech_recognition as sr
    HAS_SR = True
except ImportError:
    HAS_SR = False

try:
    import pyttsx3
    HAS_TTS = True
except ImportError:
    HAS_TTS = False

try:
    import pythoncom
    HAS_PYTHONCOM = True
except ImportError:
    HAS_PYTHONCOM = False


# ==========================================
# 1. MOTOR DE VOZ (TEXTO → VOZ ROBUSTO EN WINDOWS)
# ==========================================
class AsistenteVoz:
    """
    Gestiona pyttsx3 en un hilo dedicado con CoInitialize() para Windows
    y respaldo automático mediante System.Speech de Windows.
    """
    def __init__(self, on_estado_callback=None):
        self.habilitado = True
        self.on_estado_callback = on_estado_callback
        self._cola = queue.Queue()
        self._hilo = threading.Thread(target=self._worker, daemon=True)
        self._hilo.start()

    def _notificar_estado(self, texto, color="#94a3b8"):
        if self.on_estado_callback:
            try:
                self.on_estado_callback(texto, color)
            except Exception:
                pass

    def _hablar_con_pyttsx3(self, texto):
        if not HAS_TTS:
            return False
        try:
            engine = pyttsx3.init()
            engine.setProperty("rate", 168)
            for v in engine.getProperty("voices"):
                nombre_id = f"{v.name} {v.id}".lower()
                if any(tag in nombre_id for tag in ("spanish", "español", "es-mx", "es-es", "sabina", "helena", "raul")):
                    engine.setProperty("voice", v.id)
                    break
            engine.say(texto)
            engine.runAndWait()
            engine.stop()
            return True
        except Exception:
            return False

    def _hablar_con_windows_nativo(self, texto):
        """Respaldo nativo en Windows usando System.Speech."""
        if os.name != "nt":
            return False
        try:
            texto_seguro = texto.replace("'", " ").replace('"', " ")
            cmd = (
                "Add-Type -AssemblyName System.Speech; "
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                "$s.Rate = 1; "
                f"$s.Speak('{texto_seguro}');"
            )
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", cmd],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags
            )
            return True
        except Exception:
            return False

    def _worker(self):
        if HAS_PYTHONCOM:
            try:
                pythoncom.CoInitialize()
            except Exception:
                pass

        while True:
            texto = self._cola.get()
            if texto is None:
                break

            self._notificar_estado("🔊 Explicando respuesta...", "#38bdf8")
            ok = self._hablar_con_pyttsx3(texto)
            if not ok:
                ok = self._hablar_con_windows_nativo(texto)

            if ok:
                self._notificar_estado("Micrófono listo", "#94a3b8")
            else:
                self._notificar_estado("⚠ No se pudo reproducir audio TTS", "#fbbf24")

    def hablar(self, texto, forzar=False):
        if not self.habilitado and not forzar:
            return
        limpio = re.sub(r'[✕✓∅•→↔∧∨¬\[\]\(\)«»]', ' ', texto)
        limpio = re.sub(r'\s+', ' ', limpio).strip()
        if not limpio:
            return
        while not self._cola.empty():
            try:
                self._cola.get_nowait()
            except queue.Empty:
                break
        self._cola.put(limpio)


# ==========================================
# 2. DEFINICIÓN DE FÓRMULAS LÓGICAS
# ==========================================
class Formula:
    def __init__(self, op_type, left=None, right=None, atom=None):
        self.type = op_type
        self.left = left
        self.right = right
        self.atom = atom
        self.applied = False

    def __str__(self):
        if self.type == 'ATOM':
            return self.atom
        elif self.type == 'NOT':
            return f"¬{self.left}"
        elif self.type == 'AND':
            return f"({self.left} ∧ {self.right})"
        elif self.type == 'OR':
            return f"({self.left} ∨ {self.right})"
        elif self.type == 'IMP':
            return f"({self.left} → {self.right})"
        elif self.type == 'IFF':
            return f"({self.left} ↔ {self.right})"
        return ""


def Atom(name): return Formula('ATOM', atom=name)
def Not(child): return Formula('NOT', left=child)
def And(left, right): return Formula('AND', left=left, right=right)
def Or(left, right): return Formula('OR', left=left, right=right)
def Imp(left, right): return Formula('IMP', left=left, right=right)
def Iff(left, right): return Formula('IFF', left=left, right=right)


def formula_a_espanol(form, atom_display):
    """Traduce una fórmula lógica a español natural para explicaciones claras."""
    if form.type == 'ATOM':
        return atom_display.get(form.atom, form.atom)
    if form.type == 'NOT':
        if form.left.type == 'ATOM':
            return f"no {atom_display.get(form.left.atom, form.left.atom)}"
        return f"no se cumple que {formula_a_espanol(form.left, atom_display)}"
    if form.type == 'AND':
        return f"{formula_a_espanol(form.left, atom_display)} y {formula_a_espanol(form.right, atom_display)}"
    if form.type == 'OR':
        return f"{formula_a_espanol(form.left, atom_display)} o {formula_a_espanol(form.right, atom_display)}"
    if form.type == 'IMP':
        return f"si {formula_a_espanol(form.left, atom_display)}, entonces {formula_a_espanol(form.right, atom_display)}"
    if form.type == 'IFF':
        return f"{formula_a_espanol(form.left, atom_display)} si y solo si {formula_a_espanol(form.right, atom_display)}"
    return str(form)


def nombre_regla_natural(r_name):
    """Convierte 'R1' o 'R2 [Modus Tollens]' en 'la regla 1' para lectura natural."""
    m = re.match(r'^R(\d+)(.*)$', r_name.strip())
    if not m:
        return r_name
    num, extra = m.group(1), m.group(2).strip()
    if "Modus Tollens" in extra:
        return f"la regla {num} por contrarrecíproca"
    if "Silogismo Disyuntivo" in extra:
        return f"la regla {num} por eliminación"
    return f"la regla {num}"


# ==========================================
# 3. NODO VISUAL PARA DIBUJO NATIVO
# ==========================================
class VisualNode:
    def __init__(self, text_lines, node_type="step", edge_label=""):
        self.text_lines = text_lines
        self.node_type = node_type
        self.edge_label = edge_label
        self.children = []
        self.w = 0
        self.h = 0
        self.subtree_w = 0
        self.x = 0
        self.y = 0


# ==========================================
# 4. LECTURA DE ARCHIVOS TXT Y VALIDADOR
# ==========================================
def leer_archivo_txt(ruta):
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            with open(ruta, "r", encoding=enc) as f:
                return f.read()
        except UnicodeDecodeError:
            continue
    raise ValueError("No se pudo decodificar el archivo de texto.")


def parsear_ejemplos_txt(contenido, nombre_archivo="Archivo TXT"):
    bloques = []
    titulo_actual = None
    lineas_actuales = []

    for raw_line in contenido.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("//"):
            continue

        if (line.startswith("---") or line.startswith("===")) and len(line) >= 3:
            if lineas_actuales:
                nombre = titulo_actual or f"{nombre_archivo} #{len(bloques) + 1}"
                bloques.append((nombre, lineas_actuales))
                lineas_actuales = []
            limpio = line.strip("-= ").strip()
            titulo_actual = limpio if limpio else None
        else:
            lineas_actuales.append(line)

    if lineas_actuales:
        nombre = titulo_actual or (nombre_archivo if not bloques else f"{nombre_archivo} #{len(bloques) + 1}")
        bloques.append((nombre, lineas_actuales))

    return bloques


def validar_gramatica_lineas(lineas):
    alertas = []
    auxiliares_estar = {
        "estoy", "estas", "estás", "esta", "está", "estamos",
        "estan", "están", "estaba", "estaban", "sigo", "anda", "andan"
    }

    for num, oracion in enumerate(lineas, 1):
        texto_limpio = re.sub(r'[^\w\s]', '', oracion.lower())
        palabras = texto_limpio.split()

        for i, palabra in enumerate(palabras):
            if palabra.endswith(("ando", "iendo")) and palabra not in ("cuando",):
                if i == 0 or (palabras[i - 1] not in auxiliares_estar and palabras[i - 1] != "no"):
                    alertas.append(f"Línea {num}: Falta un verbo auxiliar (ej. 'está') antes de '{palabra}'.")

        lower_s = oracion.lower().strip()
        if lower_s.startswith("si ") and " entonces " not in lower_s:
            alertas.append(f"Línea {num}: Se detectó 'Si...' pero falta el conector 'entonces'.")
        if lower_s.endswith((" y", " o", " entonces", " si", " no")):
            alertas.append(f"Línea {num}: La regla termina de forma incompleta en un conector.")

    return alertas


# ==========================================
# 5. AUXILIARES DE EVALUACIÓN Y DEDUCCIÓN
# ==========================================
def extraer_literales_afirmados(formula):
    if formula.type == 'ATOM':
        return [(formula.atom, True)]
    if formula.type == 'NOT':
        if formula.left.type == 'ATOM':
            return [(formula.left.atom, False)]
        if formula.left.type == 'NOT':
            return extraer_literales_afirmados(formula.left.left)
        if formula.left.type == 'OR':
            l1 = extraer_literales_afirmados(Not(formula.left.left))
            l2 = extraer_literales_afirmados(Not(formula.left.right))
            if l1 is not None and l2 is not None:
                return l1 + l2
        if formula.left.type == 'IMP':
            l1 = extraer_literales_afirmados(formula.left.left)
            l2 = extraer_literales_afirmados(Not(formula.left.right))
            if l1 is not None and l2 is not None:
                return l1 + l2
    if formula.type == 'AND':
        l1 = extraer_literales_afirmados(formula.left)
        l2 = extraer_literales_afirmados(formula.right)
        if l1 is not None and l2 is not None:
            return l1 + l2
    return None


def evaluar_formula_con_hechos(formula, conocidos):
    if formula.type == 'ATOM':
        return conocidos.get(formula.atom, None)
    if formula.type == 'NOT':
        v = evaluar_formula_con_hechos(formula.left, conocidos)
        return None if v is None else (not v)
    if formula.type == 'AND':
        v1 = evaluar_formula_con_hechos(formula.left, conocidos)
        v2 = evaluar_formula_con_hechos(formula.right, conocidos)
        if v1 is False or v2 is False:
            return False
        if v1 is True and v2 is True:
            return True
        return None
    if formula.type == 'OR':
        v1 = evaluar_formula_con_hechos(formula.left, conocidos)
        v2 = evaluar_formula_con_hechos(formula.right, conocidos)
        if v1 is True or v2 is True:
            return True
        if v1 is False and v2 is False:
            return False
        return None
    if formula.type == 'IMP':
        v1 = evaluar_formula_con_hechos(formula.left, conocidos)
        v2 = evaluar_formula_con_hechos(formula.right, conocidos)
        if v1 is False or v2 is True:
            return True
        if v1 is True and v2 is False:
            return False
        return None
    if formula.type == 'IFF':
        v1 = evaluar_formula_con_hechos(formula.left, conocidos)
        v2 = evaluar_formula_con_hechos(formula.right, conocidos)
        if v1 is not None and v2 is not None:
            return v1 == v2
        return None
    return None


def encadenamiento_adelante(formulas, atom_display, usar_modus_tollens=False):
    conocidos = {}
    fuente_hecho = {}
    hechos_iniciales = []
    hechos_iniciales_natural = []
    reglas = []

    for idx, f in enumerate(formulas, 1):
        r_name = f"R{idx}"
        lits = extraer_literales_afirmados(f)
        if lits is not None and f.type not in ('IMP', 'IFF'):
            for atom, val in lits:
                val_str = "V" if val else "F"
                desc = atom_display.get(atom, atom)
                frase_lit = desc if val else f"no {desc}"
                if atom not in conocidos:
                    conocidos[atom] = val
                    fuente_hecho[atom] = r_name
                    hechos_iniciales.append(f"{r_name}: {atom} = {val_str} («{desc}»)")
                    hechos_iniciales_natural.append(f"{frase_lit} (por {nombre_regla_natural(r_name)})")
                elif conocidos[atom] != val:
                    hechos_iniciales.append(f"{r_name}: {atom} = {val_str} [CONTRADICCIÓN con {fuente_hecho[atom]}]")
        else:
            reglas.append((r_name, f))

    historial_disparos = []
    justificaciones_naturales = []
    reglas_disparadas = set()
    contradiccion = None
    contradiccion_natural = None

    cambio = True
    while cambio:
        cambio = False
        for r_name, f in reglas:
            candidatos = []
            if f.type == 'IMP':
                candidatos.append((r_name, f.left, f.right, f))
                if usar_modus_tollens:
                    candidatos.append((f"{r_name} [Modus Tollens]", Not(f.right), Not(f.left), f))
            elif f.type == 'IFF':
                candidatos.append((f"{r_name} (→)", f.left, f.right, f))
                candidatos.append((f"{r_name} (←)", f.right, f.left, f))
                if usar_modus_tollens:
                    candidatos.append((f"{r_name} (¬→)", Not(f.right), Not(f.left), f))
                    candidatos.append((f"{r_name} (¬←)", Not(f.left), Not(f.right), f))
            elif f.type == 'OR':
                candidatos.append((f"{r_name} [Silogismo Disyuntivo]", Not(f.left), f.right, f))
                candidatos.append((f"{r_name} [Silogismo Disyuntivo]", Not(f.right), f.left, f))

            for cand_id, antecedente, consecuente, orig_f in candidatos:
                if cand_id in reglas_disparadas:
                    continue

                if evaluar_formula_con_hechos(antecedente, conocidos) is True:
                    nuevos_lits = extraer_literales_afirmados(consecuente)
                    if nuevos_lits:
                        reglas_disparadas.add(cand_id)
                        conclusiones_txt = []
                        nuevas_frases_conc = []
                        ant_esp = formula_a_espanol(antecedente, atom_display)
                        regla_nat = nombre_regla_natural(cand_id)

                        for atom, val in nuevos_lits:
                            val_str = "V" if val else "F"
                            desc = atom_display.get(atom, atom)
                            frase_c = desc if val else f"no {desc}"
                            if atom in conocidos and conocidos[atom] != val:
                                contradiccion = (
                                    f"Contradicción al disparar {cand_id}: {atom} ya era "
                                    f"{'V' if conocidos[atom] else 'F'} (por {fuente_hecho[atom]}), pero se concluye {val_str}."
                                )
                                contradiccion_natural = (
                                    f"surge una contradicción al aplicar {regla_nat}, porque concluye que {frase_c}, "
                                    f"cuando ya se sabía que {desc if conocidos[atom] else 'no ' + desc}"
                                )
                                conclusiones_txt.append(f"{atom} = {val_str} [CONTRADICCIÓN]")
                            elif atom not in conocidos:
                                conocidos[atom] = val
                                fuente_hecho[atom] = cand_id
                                cambio = True
                                conclusiones_txt.append(f"{atom} = {val_str} («{desc}»)")
                                nuevas_frases_conc.append(frase_c)
                            else:
                                conclusiones_txt.append(f"{atom} = {val_str} (ya deducido)")

                        historial_disparos.append(
                            f"{cand_id} [{orig_f}] se dispara porque ({antecedente}) es V → {', '.join(conclusiones_txt)}"
                        )
                        if nuevas_frases_conc:
                            justificaciones_naturales.append(
                                f"se concluye que {', '.join(nuevas_frases_conc)}, porque {regla_nat} se activa al cumplirse que {ant_esp}"
                            )
                        if contradiccion:
                            break
            if contradiccion:
                break

    reglas_no_disparadas = []
    reglas_pendientes_nat = []
    for r_name, f in reglas:
        disparada_alguna = any(cid == r_name or cid.startswith(f"{r_name} ") for cid in reglas_disparadas)
        if not disparada_alguna:
            reglas_no_disparadas.append(f"{r_name} [{f}]: no se cumplieron sus premisas con los hechos disponibles.")
            if f.type == 'IMP':
                reglas_pendientes_nat.append(
                    f"{nombre_regla_natural(r_name)} requiere comprobar que {formula_a_espanol(f.left, atom_display)}"
                )

    # Construir explicación completa en lenguaje natural (el porqué)
    if justificaciones_naturales:
        explicacion_completa = "Por encadenamiento hacia adelante, " + "; y luego, ".join(justificaciones_naturales) + "."
        if contradiccion_natural:
            explicacion_completa += f" Además, {contradiccion_natural}."
    elif contradiccion_natural:
        explicacion_completa = f"Se detectó un problema: {contradiccion_natural}."
    elif not reglas:
        if hechos_iniciales_natural:
            explicacion_completa = f"Solo hay hechos iniciales ({', '.join(hechos_iniciales_natural)}) y ninguna regla condicional para inferir algo nuevo."
        else:
            explicacion_completa = "La base de conocimiento no contiene reglas ni hechos suficientes para deducir."
    else:
        motivo_extra = f", ya que {'; '.join(reglas_pendientes_nat[:2])}" if reglas_pendientes_nat else ""
        explicacion_completa = f"No se pudo deducir ninguna conclusión nueva porque ninguna regla cumplió sus condiciones con los hechos actuales{motivo_extra}."

    return hechos_iniciales, historial_disparos, reglas_no_disparadas, conocidos, contradiccion, explicacion_completa


def encadenamiento_atras(meta_texto, formulas, atom_dict, atom_display, parse_fn):
    hechos = {}
    reglas = []

    for idx, f in enumerate(formulas, 1):
        r_name = f"R{idx}"
        lits = extraer_literales_afirmados(f)
        if lits is not None and f.type not in ('IMP', 'IFF'):
            for atom, val in lits:
                if (atom, val) not in hechos:
                    hechos[(atom, val)] = r_name
        else:
            reglas.append((r_name, f))

    limpia = meta_texto.strip()
    limpia = re.sub(r'^[¿¡]+|[?!.]+$', '', limpia).strip()
    prefijos_voz = [
        r'^se puede demostrar que\s+',
        r'^puedes demostrar que\s+',
        r'^demuestra que\s+',
        r'^demostrar que\s+',
        r'^demostrar\s+',
        r'^es verdad que\s+',
        r'^es cierto que\s+',
        r'^dime si\s+',
        r'^entonces\s+',
    ]
    for pat in prefijos_voz:
        limpia = re.sub(pat, '', limpia, flags=re.IGNORECASE).strip()

    if not limpia:
        return False, "Por favor escribe o dicta una meta para demostrar.", [], "No indicaste ninguna meta para demostrar."

    low_g = limpia.lower().strip()
    meta_formula = None

    if low_g in atom_display:
        meta_formula = Atom(low_g)
    elif (low_g.startswith("¬") or low_g.startswith("~")) and low_g[1:].strip() in atom_display:
        meta_formula = Not(Atom(low_g[1:].strip()))
    elif low_g.startswith("no ") and low_g[3:].strip() in atom_display:
        meta_formula = Not(Atom(low_g[3:].strip()))
    else:
        saved_dict = dict(atom_dict)
        saved_disp = dict(atom_display)
        try:
            parsed_g = parse_fn(limpia)
            nuevos_atomos = set(atom_display.keys()) - set(saved_disp.keys())
            if nuevos_atomos:
                faltantes = [atom_display[a] for a in sorted(nuevos_atomos)]
                falt_txt = ", ".join(faltantes)
                msg_err = f"No se puede demostrar porque «{falt_txt}» no aparece en ninguna regla ni hecho de la base de conocimiento."
                return False, f"✗ NO SE PUEDE DEMOSTRAR: {msg_err}", [], msg_err
            meta_formula = parsed_g
        finally:
            atom_dict.clear()
            atom_dict.update(saved_dict)
            atom_display.clear()
            atom_display.update(saved_disp)

    meta_esp = formula_a_espanol(meta_formula, atom_display)

    def fmt_lit(atom, val):
        v_str = "V" if val else "F"
        desc = atom_display.get(atom, atom)
        pref = "" if val else "no "
        return f"{atom} = {v_str} («{pref}{desc}»)"

    def fmt_lit_natural(atom, val):
        desc = atom_display.get(atom, atom)
        return desc if val else f"no {desc}"

    # Devuelve: (exito, lineas_traza, cadena_pasos, razones_exito_nat, motivo_fallo_nat)
    def demostrar_formula(form, visitados, prof=0):
        indent = "   " * prof
        if form.type == 'ATOM':
            return demostrar_literal(form.atom, True, visitados, prof)
        if form.type == 'NOT':
            if form.left.type == 'ATOM':
                return demostrar_literal(form.left.atom, False, visitados, prof)
            if form.left.type == 'NOT':
                return demostrar_formula(form.left.left, visitados, prof)
            if form.left.type == 'AND':
                return demostrar_formula(Or(Not(form.left.left), Not(form.left.right)), visitados, prof)
            if form.left.type == 'OR':
                return demostrar_formula(And(Not(form.left.left), Not(form.left.right)), visitados, prof)
            if form.left.type == 'IMP':
                return demostrar_formula(And(form.left.left, Not(form.left.right)), visitados, prof)
        if form.type == 'AND':
            ok1, l1, c1, r1_nat, fail1 = demostrar_formula(form.left, visitados, prof + 1)
            if not ok1:
                return False, [f"{indent}✗ Submeta compuesta ({form}) falló en la parte izquierda:"] + l1, [], [], fail1
            ok2, l2, c2, r2_nat, fail2 = demostrar_formula(form.right, visitados, prof + 1)
            if not ok2:
                return False, [f"{indent}✗ Submeta compuesta ({form}) falló en la parte derecha:"] + l2, [], [], fail2
            return True, [f"{indent}✓ Submeta conjuntiva ({form}) demostrada:"] + l1 + l2, c1 + c2, r1_nat + r2_nat, ""
        if form.type == 'OR':
            ok1, l1, c1, r1_nat, fail1 = demostrar_formula(form.left, visitados, prof + 1)
            if ok1:
                return True, [f"{indent}✓ Submeta disyuntiva ({form}) demostrada por la opción izquierda:"] + l1, c1, r1_nat, ""
            ok2, l2, c2, r2_nat, fail2 = demostrar_formula(form.right, visitados, prof + 1)
            if ok2:
                return True, [f"{indent}✓ Submeta disyuntiva ({form}) demostrada por la opción derecha:"] + l2, c2, r2_nat, ""
            motivo = f"no se pudo probar ni que {formula_a_espanol(form.left, atom_display)} ({fail1}), ni que {formula_a_espanol(form.right, atom_display)} ({fail2})"
            return False, [f"{indent}✗ Ninguna opción de ({form}) pudo demostrarse:"] + l1 + l2, [], [], motivo

        return False, [f"{indent}✗ Estructura no soportada directamente como submeta: {form}"], [], [], "la estructura lógica de la submeta no es directa"

    def demostrar_literal(atom, val, visitados, prof=0):
        indent = "   " * prof
        etiqueta = fmt_lit(atom, val)
        lit_nat = fmt_lit_natural(atom, val)

        if (atom, val) in visitados:
            return False, [f"{indent}↺ Ciclo detectado buscando {etiqueta}; se descarta esta ruta."], [], [], f"se produjo un ciclo circular al intentar demostrar {lit_nat}"

        if (atom, val) in hechos:
            r_src = hechos[(atom, val)]
            razon = f"ya consta como hecho inicial en {nombre_regla_natural(r_src)} ({lit_nat})"
            return (
                True,
                [f"{indent}✓ {etiqueta} → Demostrada directamente por hecho inicial {r_src}."],
                [f"{r_src} (Hecho: {etiqueta})"],
                [razon],
                ""
            )

        reglas_candidatas = []
        for r_name, f in reglas:
            if f.type == 'IMP':
                cons_lits = extraer_literales_afirmados(f.right)
                if cons_lits and (atom, val) in cons_lits:
                    reglas_candidatas.append((r_name, f, f.left))
            elif f.type == 'IFF':
                r_lits = extraer_literales_afirmados(f.right)
                l_lits = extraer_literales_afirmados(f.left)
                if r_lits and (atom, val) in r_lits:
                    reglas_candidatas.append((f"{r_name} (→)", f, f.left))
                if l_lits and (atom, val) in l_lits:
                    reglas_candidatas.append((f"{r_name} (←)", f, f.right))

        if not reglas_candidatas:
            nota_opuesto = ""
            if (atom, not val) in hechos:
                r_op = hechos[(atom, not val)]
                lit_op = fmt_lit_natural(atom, not val)
                nota_opuesto = f" (Nota: su negación consta en {r_op})"
                motivo = f"en {nombre_regla_natural(r_op)} se afirma exactamente lo contrario, que {lit_op}"
            else:
                motivo = f"«{lit_nat}» no es un hecho conocido y ninguna regla permite concluirlo"
            return (
                False,
                [f"{indent}✗ {etiqueta} → No es un hecho conocido y ninguna regla la concluye.{nota_opuesto}"],
                [],
                [],
                motivo
            )

        traza_intentos = []
        motivos_fallo = []
        nuevos_visitados = visitados | {(atom, val)}
        for r_name, orig_f, antecedente in reglas_candidatas:
            traza_intentos.append(f"{indent}↳ Intentando demostrar {etiqueta} mediante {r_name}: {orig_f}")
            traza_intentos.append(f"{indent}   Submeta requerida: {antecedente}")
            ok, sub_lineas, sub_cadena, sub_razones, sub_fallo = demostrar_formula(antecedente, nuevos_visitados, prof + 1)
            traza_intentos.extend(sub_lineas)
            if ok:
                paso_cadena = f"dispara {r_name} [{orig_f}] ──▶ concluye {etiqueta}"
                ant_esp = formula_a_espanol(antecedente, atom_display)
                razon_regla = f"{nombre_regla_natural(r_name)} establece que si {ant_esp}, entonces {lit_nat}"
                return True, traza_intentos, sub_cadena + [paso_cadena], sub_razones + [razon_regla], ""
            else:
                motivos_fallo.append(
                    f"se intentó usar {nombre_regla_natural(r_name)} ({formula_a_espanol(orig_f, atom_display)}), pero {sub_fallo}"
                )

        return False, traza_intentos, [], [], "; además, ".join(motivos_fallo)

    exito, lineas_traza, cadena, razones_nat, motivo_fallo = demostrar_formula(meta_formula, set(), 0)

    if exito:
        # Eliminar duplicados manteniendo orden
        razones_unicas = list(dict.fromkeys(razones_nat))
        explicacion_porque = f"Sí, se demuestra que {meta_esp}, porque " + "; y ".join(razones_unicas) + "."
    else:
        explicacion_porque = f"No se puede demostrar que {meta_esp}, porque {motivo_fallo}."

    return exito, "\n".join(lineas_traza), cadena, explicacion_porque


# ==========================================
# 6. MOTOR LÓGICO PRINCIPAL Y ÁRBOL SEMÁNTICO
# ==========================================
def procesar_base_conocimiento(lineas):
    atom_dict = {}
    atom_display = {}
    letter_pool = "pqrstuvwxyzabcdefghijklmno"
    pool_idx = 0

    def get_atom(phrase):
        nonlocal pool_idx
        clean_disp = re.sub(r'[.,;:!?]+$', '', phrase.strip())
        norm = re.sub(r'[^\w\s]', '', clean_disp.lower()).strip()

        is_negated = False
        if norm.startswith("no "):
            is_negated = True
            norm = norm[3:].strip()
            clean_disp = re.sub(r'^no\s+', '', clean_disp, flags=re.IGNORECASE).strip()

        if norm not in atom_dict:
            if pool_idx >= len(letter_pool):
                raise ValueError("Se excedió el límite de 26 proposiciones distintas.")
            letter = letter_pool[pool_idx]
            atom_dict[norm] = letter
            atom_display[letter] = clean_disp.lower()
            pool_idx += 1

        letter = atom_dict[norm]
        return Not(Atom(letter)) if is_negated else Atom(letter)

    def parse_sentence(sentence):
        s_clean = sentence.strip().replace(",", "")
        s_low = s_clean.lower()

        if " si y solo si " in s_low:
            idx = s_low.index(" si y solo si ")
            return Iff(parse_sentence(s_clean[:idx]), parse_sentence(s_clean[idx + len(" si y solo si "):]))
        if s_low.startswith("si ") and " entonces " in s_low:
            idx = s_low.index(" entonces ")
            return Imp(parse_sentence(s_clean[3:idx]), parse_sentence(s_clean[idx + len(" entonces "):]))
        if " o " in s_low:
            idx = s_low.index(" o ")
            return Or(parse_sentence(s_clean[:idx]), parse_sentence(s_clean[idx + 3:]))
        if " y " in s_low:
            idx = s_low.index(" y ")
            return And(parse_sentence(s_clean[:idx]), parse_sentence(s_clean[idx + 3:]))

        return get_atom(s_clean)

    formulas = [parse_sentence(linea) for linea in lineas]

    dot = None
    if HAS_GRAPHVIZ:
        dot = graphviz.Digraph(comment='Tableau Semantico')
        dot.attr('graph', dpi='130', bgcolor='#ffffff', fontname='Segoe UI', ranksep='0.55', nodesep='0.45')
        dot.attr('node', fontname='Consolas', fontsize='10', shape='box', style='rounded,filled', fillcolor='#f8fafc', fontcolor='#0f172a', color='#2563eb', penwidth='1.5')
        dot.attr('edge', fontname='Segoe UI', fontsize='9', color='#64748b', fontcolor='#475569')

    node_counter = 0

    class Branch:
        def __init__(self, f_list, parent_branch=None, new_formulas=None, edge_label=""):
            nonlocal node_counter
            self.formulas = f_list
            self.closed = False
            self.contradiction = None
            self.contradiction_atom = None
            self.id = str(node_counter)
            node_counter += 1

            disp = f_list if new_formulas is None else new_formulas
            lines_str = [str(f) for f in disp]
            n_type = "root" if parent_branch is None else "step"
            self.vnode = VisualNode(lines_str, node_type=n_type, edge_label=edge_label)

            if parent_branch is not None:
                parent_branch.vnode.children.append(self.vnode)

            if dot is not None:
                dot.node(self.id, "\n".join(lines_str))
                if parent_branch is not None:
                    dot.edge(parent_branch.id, self.id, label=f" {edge_label} " if edge_label else "")

        def check_contradiction(self):
            nonlocal node_counter
            if self.closed:
                return True
            atoms = {f.atom for f in self.formulas if f.type == 'ATOM'}
            negated = {f.left.atom for f in self.formulas if f.type == 'NOT' and f.left.type == 'ATOM'}
            overlap = atoms.intersection(negated)
            if overlap:
                self.closed = True
                a = sorted(overlap)[0]
                self.contradiction_atom = a
                self.contradiction = f"{a} y ¬{a}"
                self.vnode.children.append(VisualNode(["✕ CERRADA", f"({a} y ¬{a})"], node_type="closed"))

                if dot is not None:
                    x_id = str(node_counter)
                    node_counter += 1
                    dot.node(x_id, f"✕ CERRADA\n({a} y ¬{a})", shape='box', style='rounded,filled', fillcolor='#fef2f2', color='#dc2626', fontcolor='#b91c1c')
                    dot.edge(self.id, x_id, color='#dc2626', style='bold')
                return True
            return False

    root = Branch(copy.deepcopy(formulas))
    root.check_contradiction()
    branches = [root]
    pasos = []
    paso_num = 1

    changed = True
    while changed:
        changed = False
        for b in list(branches):
            if b.closed:
                continue

            for f in b.formulas:
                if f.applied or f.type == 'ATOM' or (f.type == 'NOT' and f.left.type == 'ATOM'):
                    continue

                f_str = str(f)
                f.applied = True
                changed = True

                if f.type == 'AND' or (f.type == 'NOT' and f.left.type in ('OR', 'IMP', 'NOT')):
                    if f.type == 'AND':
                        nuevas = [copy.deepcopy(f.left), copy.deepcopy(f.right)]
                    elif f.type == 'NOT' and f.left.type == 'OR':
                        nuevas = [Not(copy.deepcopy(f.left.left)), Not(copy.deepcopy(f.left.right))]
                    elif f.type == 'NOT' and f.left.type == 'IMP':
                        nuevas = [copy.deepcopy(f.left.left), Not(copy.deepcopy(f.left.right))]
                    else:
                        nuevas = [copy.deepcopy(f.left.left)]

                    new_b = Branch(copy.deepcopy(b.formulas) + nuevas, parent_branch=b, new_formulas=nuevas, edge_label=f"{f_str} [✓]")
                    new_b.check_contradiction()
                    branches.remove(b)
                    branches.append(new_b)

                    extra = f"  [✕ Cerrada por {new_b.contradiction}]" if new_b.closed else ""
                    pasos.append(f"Paso {paso_num}: Se expande {f_str} [✓] (lineal) → {', '.join(str(x) for x in nuevas)}{extra}")
                    paso_num += 1
                    break

                else:
                    if f.type == 'OR':
                        l1, l2 = [copy.deepcopy(f.left)], [copy.deepcopy(f.right)]
                    elif f.type == 'IMP':
                        l1, l2 = [Not(copy.deepcopy(f.left))], [copy.deepcopy(f.right)]
                    elif f.type == 'IFF':
                        l1 = [copy.deepcopy(f.left), copy.deepcopy(f.right)]
                        l2 = [Not(copy.deepcopy(f.left)), Not(copy.deepcopy(f.right))]
                    elif f.type == 'NOT' and f.left.type == 'AND':
                        l1, l2 = [Not(copy.deepcopy(f.left.left))], [Not(copy.deepcopy(f.left.right))]
                    elif f.type == 'NOT' and f.left.type == 'IFF':
                        l1 = [copy.deepcopy(f.left.left), Not(copy.deepcopy(f.left.right))]
                        l2 = [Not(copy.deepcopy(f.left.left)), copy.deepcopy(f.left.right)]

                    b1 = Branch(copy.deepcopy(b.formulas) + l1, parent_branch=b, new_formulas=l1, edge_label=f"{f_str} [✓]")
                    b1.check_contradiction()

                    b2 = Branch(copy.deepcopy(b.formulas) + l2, parent_branch=b, new_formulas=l2, edge_label=f"{f_str} [✓]")
                    b2.check_contradiction()

                    branches.remove(b)
                    branches.extend([b1, b2])

                    c1 = " [✕]" if b1.closed else ""
                    c2 = " [✕]" if b2.closed else ""
                    pasos.append(f"Paso {paso_num}: Se bifurca {f_str} [✓] → Izq: {', '.join(str(x) for x in l1)}{c1} | Der: {', '.join(str(x) for x in l2)}{c2}")
                    paso_num += 1
                    break

            if changed:
                break

    for b in branches:
        if not b.closed:
            valores = []
            vistos = set()
            for f in b.formulas:
                if f.type == 'ATOM' and f.atom not in vistos:
                    valores.append(f"{f.atom} = V")
                    vistos.add(f.atom)
                elif f.type == 'NOT' and f.left.type == 'ATOM' and f.left.atom not in vistos:
                    valores.append(f"{f.left.atom} = F")
                    vistos.add(f.left.atom)

            resumen_val = ", ".join(valores) if valores else "Libre"
            b.vnode.children.append(VisualNode(["✓ ABIERTA (Modelo)", resumen_val], node_type="open"))

            if dot is not None:
                ok_id = str(node_counter)
                node_counter += 1
                dot.node(ok_id, f"✓ ABIERTA (Modelo)\n{resumen_val}", shape='box', style='rounded,filled', fillcolor='#f0fdf4', color='#16a34a', fontcolor='#15803d')
                dot.edge(b.id, ok_id, color='#16a34a', style='bold')

    return atom_dict, atom_display, parse_sentence, formulas, branches, pasos, dot, root.vnode


# ==========================================
# 7. INTERFAZ GRÁFICA CON VOZ EXPLICATIVA (TKINTER)
# ==========================================
class SistemaExpertoApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Sistema Experto // Árbol Semántico, Encadenamiento y Voz Explicativa")
        self.root.geometry("1310x810")
        self.root.minsize(1060, 680)
        self.root.configure(bg="#f1f5f9")

        self.escuchando = False
        self.tree_img = None
        self.last_png_path = None
        self.ultimo_resumen_hablado = ""
        self.ultima_explicacion_adelante = ""

        self.current_atom_dict = {}
        self.current_atom_display = {}
        self.current_parse_fn = None
        self.current_formulas = []

        self.catalogo_ejemplos = {
            "1. Ejemplo del Video (Satisfacible)": [
                "Si es de día, entonces voy a trabajar",
                "Si llueve, entonces no voy a trabajar",
                "Es de día"
            ],
            "2. Cadena Multi-Paso (Encadenamiento)": [
                "Si compilo el código, entonces funciona",
                "Si funciona, entonces termino el proyecto",
                "Si termino el proyecto, entonces apruebo la materia",
                "Compilo el código"
            ],
            "3. Ejemplo Inconsistente (Playa)": [
                "Si hace calor, entonces voy a la playa",
                "Hace calor",
                "No voy a la playa"
            ],
            "4. Paradoja Directa (Bicondicional)": [
                "Voy a trabajar si y solo si no voy a trabajar"
            ]
        }

        self._configurar_estilos()
        self._construir_ui()

        self.voz = AsistenteVoz(
            on_estado_callback=lambda txt, col: self.root.after(
                0, lambda: self.lbl_estado_voz.config(text=txt, fg=col)
            )
        )

        self._seleccionar_ejemplo("1. Ejemplo del Video (Satisfacible)", hablar=False)

    def _configurar_estilos(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TFrame", background="#f1f5f9")
        style.configure("TLabel", background="#f1f5f9", foreground="#0f172a", font=("Segoe UI", 10))
        style.configure("Treeview", font=("Consolas", 10), rowheight=24)
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"), background="#e2e8f0", foreground="#0f172a")

    def _construir_ui(self):
        header = tk.Frame(self.root, bg="#1e293b", height=56)
        header.pack(fill="x")
        header.pack_propagate(False)

        tk.Label(header, text="  Sistema Experto — Tableau, Encadenamiento y Voz Explicativa", bg="#1e293b", fg="#ffffff", font=("Segoe UI", 13, "bold")).pack(side="left", padx=12)

        btn_frame = tk.Frame(header, bg="#1e293b")
        btn_frame.pack(side="right", padx=12)

        tk.Label(btn_frame, text="Ejemplos:", bg="#1e293b", fg="#cbd5e1", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 6))

        self.combo_ejemplos = ttk.Combobox(btn_frame, values=list(self.catalogo_ejemplos.keys()), state="readonly", width=32, font=("Segoe UI", 9))
        self.combo_ejemplos.pack(side="left", padx=(0, 8))
        self.combo_ejemplos.bind("<<ComboboxSelected>>", self._al_cambiar_combo)

        tk.Button(btn_frame, text="📂 Añadir TXT...", command=self.cargar_desde_txt, bg="#0284c7", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", padx=10, pady=4, cursor="hand2").pack(side="left", padx=4)
        tk.Button(btn_frame, text="📝 TXT Muestra", command=self.crear_txt_muestra, bg="#334155", fg="white", font=("Segoe UI", 9), relief="flat", padx=10, pady=4, cursor="hand2").pack(side="left", padx=4)
        tk.Button(btn_frame, text="Limpiar", command=self.limpiar_todo, bg="#475569", fg="white", font=("Segoe UI", 9), relief="flat", padx=10, pady=4, cursor="hand2").pack(side="left", padx=4)

        # BARRA DE INTERFAZ DE VOZ
        voice_bar = tk.Frame(self.root, bg="#0f172a", height=46)
        voice_bar.pack(fill="x")
        voice_bar.pack_propagate(False)

        tk.Label(voice_bar, text="🎙️ VOZ:", bg="#0f172a", fg="#38bdf8", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(14, 8))

        self.btn_hablar_libre = tk.Button(
            voice_bar, text="🎤 Hablar con el Sistema", command=self.hablar_con_sistema,
            bg="#e11d48", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", padx=12, pady=4, cursor="hand2"
        )
        self.btn_hablar_libre.pack(side="left", padx=4)

        self.btn_dictar_regla = tk.Button(
            voice_bar, text="🎤 Dictar Regla / Hecho", command=self.dictar_regla_voz,
            bg="#7c3aed", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", padx=10, pady=4, cursor="hand2"
        )
        self.btn_dictar_regla.pack(side="left", padx=4)

        self.btn_dictar_meta = tk.Button(
            voice_bar, text="🎤 Preguntar Meta", command=self.dictar_meta_voz,
            bg="#0d9488", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", padx=10, pady=4, cursor="hand2"
        )
        self.btn_dictar_meta.pack(side="left", padx=4)

        tk.Button(
            voice_bar, text="🔊 Explicar en Voz", command=self.leer_respuesta_actual,
            bg="#334155", fg="white", font=("Segoe UI", 9), relief="flat", padx=10, pady=4, cursor="hand2"
        ).pack(side="left", padx=4)

        self.var_voz_auto = tk.BooleanVar(value=True)
        tk.Checkbutton(
            voice_bar, text="Explicar siempre con voz",
            variable=self.var_voz_auto, command=self._toggle_voz_auto,
            bg="#0f172a", fg="#e2e8f0", selectcolor="#1e293b", activebackground="#0f172a",
            activeforeground="white", font=("Segoe UI", 9), cursor="hand2"
        ).pack(side="left", padx=10)

        self.lbl_estado_voz = tk.Label(
            voice_bar, text="Micrófono listo", bg="#0f172a", fg="#94a3b8", font=("Segoe UI", 9, "italic")
        )
        self.lbl_estado_voz.pack(side="right", padx=14)

        # CONTENEDOR PRINCIPAL
        main_pane = tk.PanedWindow(self.root, orient="horizontal", bg="#cbd5e1", sashwidth=5)
        main_pane.pack(fill="both", expand=True, padx=10, pady=10)

        # PANEL IZQUIERDO
        left_panel = tk.Frame(main_pane, bg="#f1f5f9", width=470)
        main_pane.add(left_panel, minsize=400)

        card_input = tk.Frame(left_panel, bg="#ffffff", bd=1, relief="solid")
        card_input.pack(fill="x", pady=(0, 8))

        top_input_bar = tk.Frame(card_input, bg="#ffffff")
        top_input_bar.pack(fill="x", padx=10, pady=(8, 2))

        tk.Label(top_input_bar, text="1. Base de Conocimiento (una regla o hecho por línea)", bg="#ffffff", fg="#1e293b", font=("Segoe UI", 10, "bold")).pack(side="left")
        tk.Button(top_input_bar, text="💾 Guardar TXT", command=self.guardar_reglas_txt, bg="#f1f5f9", fg="#334155", font=("Segoe UI", 8, "bold"), relief="flat", padx=8, pady=2, cursor="hand2").pack(side="right")

        tk.Label(card_input, text="Conectores: «y», «o», «no», «si... entonces», «si y solo si»", bg="#ffffff", fg="#64748b", font=("Segoe UI", 8)).pack(anchor="w", padx=10, pady=(0, 4))

        self.txt_reglas = tk.Text(card_input, height=6, font=("Segoe UI", 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, padx=6, pady=6)
        self.txt_reglas.pack(fill="x", padx=10, pady=4)

        action_bar = tk.Frame(card_input, bg="#ffffff")
        action_bar.pack(fill="x", padx=10, pady=(4, 10))

        tk.Button(action_bar, text="▶ Evaluar Base de Conocimiento", command=lambda: self.evaluar(hablar=True), bg="#2563eb", fg="white", font=("Segoe UI", 10, "bold"), relief="flat", padx=14, pady=6, cursor="hand2").pack(side="left")
        tk.Button(action_bar, text="Revisar Gramática", command=self.solo_validar_gramatica, bg="#e2e8f0", fg="#1e293b", font=("Segoe UI", 9), relief="flat", padx=10, pady=6, cursor="hand2").pack(side="right")

        self.lbl_alerta = tk.Label(left_panel, text="", bg="#fef3c7", fg="#92400e", font=("Segoe UI", 9), justify="left", anchor="w", padx=10, pady=6, wraplength=440)

        card_atoms = tk.Frame(left_panel, bg="#ffffff", bd=1, relief="solid")
        card_atoms.pack(fill="both", expand=True, pady=(0, 8))

        tk.Label(card_atoms, text="2. Extractor de Átomos (Proposiciones Simples)", bg="#ffffff", fg="#1e293b", font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=10, pady=(8, 4))

        self.tree_atoms = ttk.Treeview(card_atoms, columns=("letra", "significado"), show="headings", height=4)
        self.tree_atoms.heading("letra", text="Átomo")
        self.tree_atoms.heading("significado", text="Proposición Simple")
        self.tree_atoms.column("letra", width=70, anchor="center")
        self.tree_atoms.column("significado", width=340, anchor="w")
        self.tree_atoms.pack(fill="both", expand=True, padx=10, pady=(0, 8))

        card_forms = tk.Frame(left_panel, bg="#ffffff", bd=1, relief="solid")
        card_forms.pack(fill="both", expand=True)

        tk.Label(card_forms, text="3. Traductor de Reglas a Fórmulas Lógicas", bg="#ffffff", fg="#1e293b", font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=10, pady=(8, 4))

        self.tree_forms = ttk.Treeview(card_forms, columns=("id", "texto", "formula"), show="headings", height=4)
        self.tree_forms.heading("id", text="Regla")
        self.tree_forms.heading("texto", text="Texto Original")
        self.tree_forms.heading("formula", text="Fórmula")
        self.tree_forms.column("id", width=55, anchor="center")
        self.tree_forms.column("texto", width=230, anchor="w")
        self.tree_forms.column("formula", width=130, anchor="center")
        self.tree_forms.pack(fill="both", expand=True, padx=10, pady=(0, 8))

        # PANEL DERECHO
        right_panel = tk.Frame(main_pane, bg="#f1f5f9")
        main_pane.add(right_panel, minsize=540)

        self.banner_resultado = tk.Label(right_panel, text="Presiona 'Evaluar Base de Conocimiento' para iniciar.", bg="#e2e8f0", fg="#1e293b", font=("Segoe UI", 10, "bold"), pady=10, padx=12, anchor="w", justify="left", wraplength=740)
        self.banner_resultado.pack(fill="x", pady=(0, 8))

        self.notebook = ttk.Notebook(right_panel)
        self.notebook.pack(fill="both", expand=True)

        # PESTAÑA 1: Árbol Semántico Visual
        tab_grafico = tk.Frame(self.notebook, bg="#ffffff")
        self.notebook.add(tab_grafico, text=" 4. Árbol Semántico ")

        toolbar_graph = tk.Frame(tab_grafico, bg="#f8fafc", height=34)
        toolbar_graph.pack(fill="x")
        self.lbl_modo_grafico = tk.Label(toolbar_graph, text="Usa las barras o la rueda del ratón para desplazarte por el árbol.", bg="#f8fafc", fg="#64748b", font=("Segoe UI", 8))
        self.lbl_modo_grafico.pack(side="left", padx=10, pady=6)
        tk.Button(toolbar_graph, text="Exportar Diagrama...", command=self.guardar_png, bg="#e2e8f0", fg="#0f172a", font=("Segoe UI", 8, "bold"), relief="flat", padx=8, pady=2, cursor="hand2").pack(side="right", padx=10, pady=4)

        canvas_container = tk.Frame(tab_grafico, bg="#ffffff")
        canvas_container.pack(fill="both", expand=True)

        self.canvas = tk.Canvas(canvas_container, bg="#ffffff", highlightthickness=0)
        hbar = ttk.Scrollbar(canvas_container, orient="horizontal", command=self.canvas.xview)
        vbar = ttk.Scrollbar(canvas_container, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=hbar.set, yscrollcommand=vbar.set)

        vbar.pack(side="right", fill="y")
        hbar.pack(side="bottom", fill="x")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.bind("<MouseWheel>", lambda e: self.canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"))

        # PESTAÑA 2: Modelos Tableau
        tab_modelos = tk.Frame(self.notebook, bg="#ffffff")
        self.notebook.add(tab_modelos, text=" 5. Modelos Tableau ")

        self.txt_reporte = tk.Text(tab_modelos, font=("Consolas", 10), bg="#ffffff", fg="#0f172a", relief="flat", padx=12, pady=12, state="disabled", wrap="word")
        self.txt_reporte.pack(fill="both", expand=True)

        # PESTAÑA 3: Encadenamiento hacia ADELANTE
        tab_adelante = tk.Frame(self.notebook, bg="#ffffff")
        self.notebook.add(tab_adelante, text=" 6. Encadenamiento Adelante ")

        bar_adelante = tk.Frame(tab_adelante, bg="#f8fafc", height=38)
        bar_adelante.pack(fill="x")
        tk.Label(bar_adelante, text="Deduce todo lo posible a partir de los hechos iniciales:", bg="#f8fafc", fg="#334155", font=("Segoe UI", 9, "bold")).pack(side="left", padx=10, pady=8)

        self.var_modus_tollens = tk.BooleanVar(value=False)
        tk.Checkbutton(
            bar_adelante, text="Incluir Modus Tollens (contrarrecíproca)",
            variable=self.var_modus_tollens, command=self._actualizar_adelante,
            bg="#f8fafc", fg="#0f172a", font=("Segoe UI", 9), cursor="hand2"
        ).pack(side="right", padx=10)

        self.txt_adelante = tk.Text(tab_adelante, font=("Consolas", 10), bg="#ffffff", fg="#0f172a", relief="flat", padx=12, pady=12, state="disabled", wrap="word")
        self.txt_adelante.pack(fill="both", expand=True)

        # PESTAÑA 4: Encadenamiento hacia ATRÁS
        tab_atras = tk.Frame(self.notebook, bg="#ffffff")
        self.notebook.add(tab_atras, text=" 7. Encadenamiento Atrás ")

        bar_atras = tk.Frame(tab_atras, bg="#f8fafc")
        bar_atras.pack(fill="x", padx=10, pady=10)

        tk.Label(bar_atras, text="Meta a demostrar (ej. «¿voy a trabajar?» o «q»):", bg="#f8fafc", fg="#1e293b", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 4))

        input_meta_row = tk.Frame(bar_atras, bg="#f8fafc")
        input_meta_row.pack(fill="x")

        self.entry_meta = tk.Entry(input_meta_row, font=("Segoe UI", 10), bg="#ffffff", fg="#0f172a", relief="solid", bd=1)
        self.entry_meta.pack(side="left", fill="x", expand=True, ipady=4, padx=(0, 8))
        self.entry_meta.insert(0, "¿voy a trabajar?")
        self.entry_meta.bind("<Return>", lambda _e: self.ejecutar_encadenamiento_atras(hablar=True))

        tk.Button(
            input_meta_row, text="🎤 Dictar Meta", command=self.dictar_meta_voz,
            bg="#7c3aed", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", padx=10, pady=5, cursor="hand2"
        ).pack(side="left", padx=(0, 6))

        tk.Button(
            input_meta_row, text="🔍 Demostrar Meta", command=lambda: self.ejecutar_encadenamiento_atras(hablar=True),
            bg="#0d9488", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", padx=12, pady=5, cursor="hand2"
        ).pack(side="right")

        self.banner_meta = tk.Label(
            tab_atras, text="Ingresa o dicta una meta arriba y presiona 'Demostrar Meta'.",
            bg="#e2e8f0", fg="#1e293b", font=("Segoe UI", 10, "bold"), pady=8, padx=12, anchor="w", justify="left", wraplength=740
        )
        self.banner_meta.pack(fill="x", padx=10, pady=(0, 6))

        self.txt_atras = tk.Text(tab_atras, font=("Consolas", 10), bg="#ffffff", fg="#0f172a", relief="flat", padx=12, pady=10, state="disabled", wrap="word")
        self.txt_atras.pack(fill="both", expand=True)

    # ==========================================
    # CONTROL DE RECONOCIMIENTO Y SÍNTESIS DE VOZ
    # ==========================================
    def _toggle_voz_auto(self):
        self.voz.habilitado = self.var_voz_auto.get()

    def leer_respuesta_actual(self):
        if self.ultimo_resumen_hablado:
            self.voz.hablar(self.ultimo_resumen_hablado, forzar=True)
        else:
            self.voz.hablar("El sistema de voz está activo. Dicta una regla o haz una pregunta.", forzar=True)

    def _capturar_audio_hilo(self, modo):
        if not HAS_SR:
            self.root.after(0, lambda: messagebox.showerror(
                "Librería faltante", "No se encontró SpeechRecognition en este intérprete."
            ))
            return

        if self.escuchando:
            return

        self.escuchando = True
        self.btn_hablar_libre.config(state="disabled")
        self.btn_dictar_regla.config(state="disabled")
        self.btn_dictar_meta.config(state="disabled")
        self.lbl_estado_voz.config(text="🔴 Escuchando... habla ahora", fg="#f87171")

        def grabar_con_sounddevice():
            import numpy as np
            import sounddevice as sd

            fs = 16000
            bloque = 1600
            frames = []
            hablando = False
            bloques_silencio = 0
            umbral_voz = 280

            with sd.InputStream(samplerate=fs, channels=1, dtype="int16", blocksize=bloque) as stream:
                for step in range(120):
                    data, _ = stream.read(bloque)
                    energia = int(np.abs(data.astype(np.int32)).mean())

                    if energia > umbral_voz:
                        hablando = True
                        bloques_silencio = 0
                        frames.append(data.tobytes())
                    elif hablando:
                        frames.append(data.tobytes())
                        bloques_silencio += 1
                        if bloques_silencio >= 10:
                            break
                    elif len(frames) == 0 and step >= 60:
                        raise sr.WaitTimeoutError()

            if not frames:
                raise sr.WaitTimeoutError()
            return sr.AudioData(b"".join(frames), fs, 2)

        def worker():
            texto_reconocido = None
            error_msg = None
            try:
                recognizer = sr.Recognizer()
                recognizer.pause_threshold = 0.9

                try:
                    with sr.Microphone() as source:
                        recognizer.adjust_for_ambient_noise(source, duration=0.4)
                        audio = recognizer.listen(source, timeout=6, phrase_time_limit=12)
                except (AttributeError, OSError) as e_mic:
                    if "PyAudio" in str(e_mic) or "pyaudio" in str(e_mic).lower():
                        try:
                            audio = grabar_con_sounddevice()
                        except ImportError:
                            raise RuntimeError(
                                "Falta librería de audio. Ejecuta 'pip install pyaudio' o 'pip install sounddevice'."
                            )
                    else:
                        raise

                self.root.after(0, lambda: self.lbl_estado_voz.config(text="⏳ Procesando voz...", fg="#facc15"))
                texto_reconocido = recognizer.recognize_google(audio, language="es-MX")
            except sr.WaitTimeoutError:
                error_msg = "No se detectó voz a tiempo. Intenta de nuevo."
            except sr.UnknownValueError:
                error_msg = "No se pudo entender lo que dijiste."
            except sr.RequestError as e:
                error_msg = f"Error de conexión con el servicio de voz: {e}"
            except Exception as e:
                error_msg = str(e)

            def finalizar():
                self.escuchando = False
                self.btn_hablar_libre.config(state="normal")
                self.btn_dictar_regla.config(state="normal")
                self.btn_dictar_meta.config(state="normal")
                if error_msg:
                    self.lbl_estado_voz.config(text=f"⚠ {error_msg}", fg="#fbbf24")
                    self.voz.hablar(error_msg, forzar=True)
                elif texto_reconocido:
                    self.lbl_estado_voz.config(text=f"✓ Dijiste: «{texto_reconocido}»", fg="#4ade80")
                    if modo == "auto":
                        self._procesar_voz_inteligente(texto_reconocido)
                    elif modo == "regla":
                        self._procesar_regla_dictada(texto_reconocido)
                    else:
                        self._procesar_meta_dictada(texto_reconocido)

            self.root.after(0, finalizar)

        threading.Thread(target=worker, daemon=True).start()

    def hablar_con_sistema(self):
        self._capturar_audio_hilo(modo="auto")

    def dictar_regla_voz(self):
        self._capturar_audio_hilo(modo="regla")

    def dictar_meta_voz(self):
        self._capturar_audio_hilo(modo="meta")

    def _clasificar_mensaje_voz(self, texto):
        t = texto.strip()
        low = re.sub(r'[¿¡?!.,]', '', t.lower()).strip()

        if low in ("evaluar", "evaluar base", "evaluar base de conocimiento", "calcular", "analizar", "construir árbol", "construir arbol"):
            return "EVALUAR"
        if low in ("limpiar", "limpiar todo", "borrar todo", "reiniciar"):
            return "LIMPIAR"
        if any(k in low for k in ("que se concluye", "qué se concluye", "que concluyes", "qué concluyes", "deducir todo", "encadenamiento adelante", "encadenamiento hacia adelante", "por que", "por qué")):
            return "ADELANTE"

        if (low.startswith("si ") and " entonces " in low) or " si y solo si " in low or " o " in low or " y " in low:
            return "REGLA"

        prefijos_pregunta = (
            "¿", "se puede", "puedes", "demuestra", "demostrar",
            "es verdad", "es cierto", "dime si", "entonces ",
            "voy a ", "puedo ", "esta ", "está ", "hay ", "suena ", "funciona ", "termino ", "apruebo "
        )
        if t.startswith("¿") or t.endswith("?") or any(low.startswith(p) for p in prefijos_pregunta):
            return "PREGUNTA"

        return "REGLA"

    def _procesar_voz_inteligente(self, texto):
        tipo = self._clasificar_mensaje_voz(texto)
        if tipo == "EVALUAR":
            self.evaluar(hablar=True)
        elif tipo == "LIMPIAR":
            self.limpiar_todo()
            self.voz.hablar("Listo, la base de conocimiento quedó vacía.", forzar=True)
        elif tipo == "ADELANTE":
            self.notebook.select(2)
            if not self.current_formulas:
                self.evaluar(hablar=False)
            else:
                self._actualizar_adelante()
            self.ultimo_resumen_hablado = self.ultima_explicacion_adelante
            self.voz.hablar(self.ultima_explicacion_adelante, forzar=True)
        elif tipo == "PREGUNTA":
            self._procesar_meta_dictada(texto)
        else:
            self._procesar_regla_dictada(texto)

    def _procesar_regla_dictada(self, texto):
        cmd = texto.strip().lower()
        if cmd in ("evaluar", "evaluar base de conocimiento", "calcular", "construir árbol", "construir arbol"):
            self.evaluar(hablar=True)
            return
        if cmd in ("limpiar", "limpiar todo", "borrar todo"):
            self.limpiar_todo()
            self.voz.hablar("Base de conocimiento limpia.", forzar=True)
            return

        frase_formateada = texto.strip()
        if frase_formateada:
            frase_formateada = frase_formateada[0].upper() + frase_formateada[1:]

        contenido_actual = self.txt_reglas.get("1.0", tk.END).strip()
        if contenido_actual:
            self.txt_reglas.insert(tk.END, f"\n{frase_formateada}")
        else:
            self.txt_reglas.delete("1.0", tk.END)
            self.txt_reglas.insert("1.0", frase_formateada)

        alertas = validar_gramatica_lineas([frase_formateada])
        if alertas:
            self.lbl_alerta.config(text="⚠ Advertencia en dictado:\n" + "\n".join(alertas))
            self.lbl_alerta.pack(fill="x", pady=(0, 8), after=self.txt_reglas.master)
            self.voz.hablar(f"Agregado: {frase_formateada}. Atención: {alertas[0]}", forzar=True)
            return

        self.lbl_alerta.pack_forget()
        self.evaluar(hablar=False)

        # Combinar la deducción adelante (si existe) con el estado del árbol semántico
        respuesta = f"Agregado: {frase_formateada}. {self.ultima_explicacion_adelante} Además, {self.ultimo_resumen_hablado}"
        self.ultimo_resumen_hablado = respuesta
        self.voz.hablar(respuesta, forzar=True)

    def _procesar_meta_dictada(self, texto):
        pregunta = texto.strip()
        if not pregunta.startswith("¿"):
            pregunta = f"¿{pregunta}?"
        self.entry_meta.delete(0, tk.END)
        self.entry_meta.insert(0, pregunta)
        self.notebook.select(3)
        if not self.current_formulas:
            self.evaluar(hablar=False)
        self.ejecutar_encadenamiento_atras(hablar=True)

    # ==========================================
    # GESTIÓN DE EJEMPLOS Y ARCHIVOS TXT
    # ==========================================
    def _seleccionar_ejemplo(self, clave, hablar=False):
        if clave not in self.catalogo_ejemplos:
            return
        self.combo_ejemplos.set(clave)
        self.txt_reglas.delete("1.0", tk.END)
        self.txt_reglas.insert("1.0", "\n".join(self.catalogo_ejemplos[clave]))
        self.evaluar(hablar=hablar)

    def _al_cambiar_combo(self, _event=None):
        self._seleccionar_ejemplo(self.combo_ejemplos.get(), hablar=False)

    def cargar_desde_txt(self):
        ruta = filedialog.askopenfilename(
            title="Seleccionar archivo de ejemplos (.txt)",
            filetypes=[("Archivos de texto", "*.txt"), ("Todos los archivos", "*.*")]
        )
        if not ruta:
            return

        try:
            contenido = leer_archivo_txt(ruta)
            nombre_base = os.path.splitext(os.path.basename(ruta))[0]
            bloques = parsear_ejemplos_txt(contenido, nombre_archivo=nombre_base)

            if not bloques:
                messagebox.showwarning("Archivo vacío", "El archivo .txt no contiene reglas válidas.")
                return

            primera_clave = None
            for titulo, lineas in bloques:
                clave = f"[TXT] {titulo}"
                contador = 2
                while clave in self.catalogo_ejemplos:
                    clave = f"[TXT] {titulo} ({contador})"
                    contador += 1
                self.catalogo_ejemplos[clave] = lineas
                if primera_clave is None:
                    primera_clave = clave

            self.combo_ejemplos["values"] = list(self.catalogo_ejemplos.keys())
            self._seleccionar_ejemplo(primera_clave, hablar=True)

            if len(bloques) > 1:
                messagebox.showinfo("Ejemplos cargados", f"Se añadieron {len(bloques)} ejemplos al menú desplegable superior.")
        except Exception as e:
            messagebox.showerror("Error al leer TXT", f"No se pudo cargar el archivo:\n{e}")

    def guardar_reglas_txt(self):
        lineas = self._obtener_lineas()
        if not lineas:
            messagebox.showwarning("Sin reglas", "No hay reglas escritas para guardar.")
            return

        ruta = filedialog.asksaveasfilename(
            title="Guardar reglas como TXT",
            defaultextension=".txt",
            filetypes=[("Archivo de texto", "*.txt")],
            initialfile="mis_reglas.txt"
        )
        if ruta:
            with open(ruta, "w", encoding="utf-8") as f:
                f.write("# Base de conocimiento exportada\n")
                f.write("\n".join(lineas) + "\n")
            messagebox.showinfo("Guardado", f"Reglas guardadas en:\n{ruta}")

    def crear_txt_muestra(self):
        ruta = filedialog.asksaveasfilename(
            title="Guardar archivo TXT de muestra con varios ejemplos",
            defaultextension=".txt",
            filetypes=[("Archivo de texto", "*.txt")],
            initialfile="banco_ejemplos.txt"
        )
        if not ruta:
            return

        contenido_muestra = "\n".join([
            "# Archivo de ejemplos para el Sistema Experto",
            "# Separa múltiples ejemplos usando '--- Nombre del ejemplo ---'",
            "",
            "--- Ejemplo A: Alarma de Casa ---",
            "Si se abre la puerta y la alarma está activa, entonces suena la sirena",
            "Se abre la puerta",
            "La alarma está activa",
            "",
            "--- Ejemplo B: Cadena Académica ---",
            "Si compilo el código, entonces funciona",
            "Si funciona, entonces termino el proyecto",
            "Compilo el código",
            "",
            "--- Ejemplo C: Decisión de Fin de Semana ---",
            "Voy al cine o me quedo en casa",
            "Si voy al cine, entonces compro palomitas",
            "No compro palomitas"
        ])

        with open(ruta, "w", encoding="utf-8") as f:
            f.write(contenido_muestra + "\n")

        if messagebox.askyesno("TXT Creado", f"Archivo creado en:\n{ruta}\n\n¿Deseas cargarlo ahora mismo?"):
            bloques = parsear_ejemplos_txt(contenido_muestra, nombre_archivo=os.path.splitext(os.path.basename(ruta))[0])
            primera = None
            for titulo, lineas in bloques:
                clave = f"[TXT] {titulo}"
                self.catalogo_ejemplos[clave] = lineas
                if primera is None:
                    primera = clave
            self.combo_ejemplos["values"] = list(self.catalogo_ejemplos.keys())
            self._seleccionar_ejemplo(primera, hablar=True)

    # ==========================================
    # ACCIONES DE EVALUACIÓN Y RENDERIZADO
    # ==========================================
    def limpiar_todo(self):
        self.txt_reglas.delete("1.0", tk.END)
        self.lbl_alerta.pack_forget()
        for item in self.tree_atoms.get_children():
            self.tree_atoms.delete(item)
        for item in self.tree_forms.get_children():
            self.tree_forms.delete(item)
        self.canvas.delete("all")
        self.tree_img = None
        self.last_png_path = None
        self.ultimo_resumen_hablado = ""
        self.ultima_explicacion_adelante = ""
        self.current_atom_dict = {}
        self.current_atom_display = {}
        self.current_parse_fn = None
        self.current_formulas = []
        self.banner_resultado.config(text="Base de conocimiento limpia. Ingresa o dicta nuevas reglas.", bg="#e2e8f0", fg="#1e293b")
        self.banner_meta.config(text="Ingresa o dicta una meta arriba y presiona 'Demostrar Meta'.", bg="#e2e8f0", fg="#1e293b")
        self._escribir_widget(self.txt_reporte, "")
        self._escribir_widget(self.txt_adelante, "")
        self._escribir_widget(self.txt_atras, "")

    def _obtener_lineas(self):
        raw = self.txt_reglas.get("1.0", tk.END)
        return [l.strip() for l in raw.splitlines() if l.strip() and not l.strip().startswith("#")]

    def solo_validar_gramatica(self):
        lineas = self._obtener_lineas()
        if not lineas:
            messagebox.showinfo("Validación", "Escribe o dicta al menos una regla o hecho primero.")
            return
        alertas = validar_gramatica_lineas(lineas)
        if alertas:
            self.lbl_alerta.config(text="⚠ Advertencia sintáctica:\n" + "\n".join(alertas))
            self.lbl_alerta.pack(fill="x", pady=(0, 8), after=self.txt_reglas.master)
            self.voz.hablar(f"Se detectaron advertencias sintácticas: {alertas[0]}")
        else:
            self.lbl_alerta.pack_forget()
            messagebox.showinfo("Validación", "✓ No se detectaron errores de conectores ni verbos auxiliares.")
            self.voz.hablar("No se detectaron errores de conectores porque todas las reglas están bien estructuradas.")

    def evaluar(self, hablar=True):
        lineas = self._obtener_lineas()
        if not lineas:
            messagebox.showwarning("Entrada vacía", "Por favor ingresa o dicta al menos una regla o hecho.")
            return

        alertas = validar_gramatica_lineas(lineas)
        if alertas:
            self.lbl_alerta.config(text="⚠ Posible error de redacción:\n" + "\n".join(alertas))
            self.lbl_alerta.pack(fill="x", pady=(0, 8), after=self.txt_reglas.master)
            detalle_alertas = "\n".join(alertas)
            msg_confirm = f"Se detectaron posibles errores de redacción:\n\n{detalle_alertas}\n\n¿Deseas continuar de todos modos? (Elige 'No' para corregirlas)"
            if not messagebox.askyesno("Advertencia de Conectores", msg_confirm):
                return
        else:
            self.lbl_alerta.pack_forget()

        try:
            atom_dict, atom_display, parse_fn, formulas, branches, pasos, dot, vroot = procesar_base_conocimiento(lineas)
        except Exception as e:
            messagebox.showerror("Error al procesar", f"Ocurrió un error al analizar las reglas:\n{e}")
            return

        self.current_atom_dict = atom_dict
        self.current_atom_display = atom_display
        self.current_parse_fn = parse_fn
        self.current_formulas = formulas

        for item in self.tree_atoms.get_children():
            self.tree_atoms.delete(item)
        for letra, significado in atom_display.items():
            self.tree_atoms.insert("", tk.END, values=(letra, significado))

        for item in self.tree_forms.get_children():
            self.tree_forms.delete(item)
        for i, (linea, form) in enumerate(zip(lineas, formulas), 1):
            self.tree_forms.insert("", tk.END, values=(f"R{i}", linea, str(form)))

        ramas_abiertas = [b for b in branches if not b.closed]
        ramas_cerradas = [b for b in branches if b.closed]

        lineas_rep = [
            "========================================================",
            " DESARROLLO PASO A PASO DEL ÁRBOL SEMÁNTICO",
            "========================================================\n"
        ]
        if pasos:
            for p in pasos:
                lineas_rep.append(" • " + p)
        else:
            lineas_rep.append(" • Todas las premisas ya son literales simples (no requieren expansión).")

        lineas_rep.extend([
            "\n========================================================",
            f" RESUMEN DE RAMAS ({len(ramas_abiertas)} abierta(s), {len(ramas_cerradas)} cerrada(s))",
            "========================================================\n"
        ])

        resumen_voz_condiciones = []
        contradicciones_naturales = []
        for idx, b in enumerate(branches, 1):
            if b.closed:
                lineas_rep.append(f"Rama {idx}: [✕] CERRADA — Contradicción ({b.contradiction})\n")
                if b.contradiction_atom and b.contradiction_atom in atom_display:
                    prop_c = atom_display[b.contradiction_atom]
                    contradicciones_naturales.append(f"«{prop_c}» resulta verdadera y falsa al mismo tiempo")
            else:
                lineas_rep.append(f"Rama {idx}: [✓] ABIERTA — Condiciones en las que todo se cumple:")
                vistos = set()
                conds_rama = []
                for f in b.formulas:
                    if f.type == 'ATOM' and f.atom not in vistos:
                        lineas_rep.append(f"    * {f.atom} = V  ({atom_display[f.atom]})")
                        conds_rama.append(f"{atom_display[f.atom]} es verdadero")
                        vistos.add(f.atom)
                    elif f.type == 'NOT' and f.left.type == 'ATOM' and f.left.atom not in vistos:
                        lineas_rep.append(f"    * {f.left.atom} = F  (no {atom_display[f.left.atom]})")
                        conds_rama.append(f"no {atom_display[f.left.atom]}")
                        vistos.add(f.left.atom)
                for letra, desc in atom_display.items():
                    if letra not in vistos:
                        lineas_rep.append(f"    * {letra} = Libre (V o F)  ({desc})")
                lineas_rep.append("")
                if not resumen_voz_condiciones and conds_rama:
                    resumen_voz_condiciones = conds_rama

        self._escribir_widget(self.txt_reporte, "\n".join(lineas_rep))

        if len(ramas_abiertas) == 0:
            motivo_cierre = list(dict.fromkeys(contradicciones_naturales))[0] if contradicciones_naturales else "todas las ramas cerraron por contradicción"
            explicacion_tableau = f"la base de conocimiento es inconsistente, porque {motivo_cierre}"
            self.banner_resultado.config(
                text=f"✕ INCONSISTENTE (∅): {explicacion_tableau[0].upper() + explicacion_tableau[1:]}.",
                bg="#fee2e2", fg="#991b1b"
            )
            self.ultimo_resumen_hablado = explicacion_tableau[0].upper() + explicacion_tableau[1:] + "."
        else:
            cond_txt = ", ".join(resumen_voz_condiciones)
            explicacion_tableau = (
                f"la base de conocimiento es satisfacible porque existe al menos una rama abierta sin contradicciones, "
                f"donde {cond_txt}"
            )
            self.banner_resultado.config(
                text=f"✓ SATISFACIBLE ({len(ramas_abiertas)} rama abierta): Se cumple porque {cond_txt}.",
                bg="#dcfce7", fg="#166534"
            )
            self.ultimo_resumen_hablado = explicacion_tableau[0].upper() + explicacion_tableau[1:] + "."

        self._actualizar_adelante()
        if self.entry_meta.get().strip():
            self.ejecutar_encadenamiento_atras(hablar=False)

        self._renderizar_arbol(dot, vroot)

        if hablar:
            self.voz.hablar(self.ultimo_resumen_hablado)

    def _actualizar_adelante(self):
        if not self.current_formulas:
            return

        hechos_ini, disparos, no_disparadas, conocidos, contra, explicacion_completa = encadenamiento_adelante(
            self.current_formulas,
            self.current_atom_display,
            usar_modus_tollens=self.var_modus_tollens.get()
        )
        self.ultima_explicacion_adelante = explicacion_completa

        out = [
            "========================================================",
            " EXPLICACIÓN EN LENGUAJE NATURAL (POR QUÉ)",
            "========================================================",
            f" {explicacion_completa}\n",
            "========================================================",
            " DETALLE TÉCNICO — ENCADENAMIENTO HACIA ADELANTE",
            "========================================================\n",
            "1. HECHOS INICIALES DETECTADOS:"
        ]
        if hechos_ini:
            for h in hechos_ini:
                out.append(f"   • {h}")
        else:
            out.append("   • (Ningún hecho simple inicial en la base de conocimiento)")

        out.append("\n2. ORDEN DE DISPARO DE REGLAS:")
        if disparos:
            for num, d in enumerate(disparos, 1):
                out.append(f"   {num}. {d}")
        else:
            out.append("   • Ninguna regla pudo dispararse con los hechos disponibles.")

        if contra:
            out.append(f"\n   [!] ALERTA: {contra}")

        if no_disparadas:
            out.append("\n3. REGLAS NO DISPARADAS:")
            for nd in no_disparadas:
                out.append(f"   • {nd}")

        out.append("\n4. CONCLUSIONES FINALES OBTENIDAS (BASE DE HECHOS):")
        if conocidos:
            for atom in self.current_atom_display:
                desc = self.current_atom_display[atom]
                if atom in conocidos:
                    val_str = "V" if conocidos[atom] else "F"
                    out.append(f"   * {atom} = {val_str}  ({desc})")
                else:
                    out.append(f"   * {atom} = Indeterminado  ({desc})")
        else:
            out.append("   * No se concluyó ningún valor de verdad.")

        self._escribir_widget(self.txt_adelante, "\n".join(out))

    def ejecutar_encadenamiento_atras(self, hablar=True):
        if not self.current_formulas or self.current_parse_fn is None:
            messagebox.showinfo("Sin base", "Primero evalúa una base de conocimiento.")
            return

        meta_txt = self.entry_meta.get().strip()
        if not meta_txt:
            messagebox.showwarning("Meta vacía", "Escribe o dicta una meta para intentar demostrarla (ej. '¿voy a trabajar?').")
            return

        exito, traza, cadena, explicacion_porque = encadenamiento_atras(
            meta_txt,
            self.current_formulas,
            self.current_atom_dict,
            self.current_atom_display,
            self.current_parse_fn
        )

        if exito:
            self.banner_meta.config(
                text=f"✓ {explicacion_porque}",
                bg="#dcfce7", fg="#166534"
            )
        else:
            self.banner_meta.config(
                text=f"✗ {explicacion_porque}",
                bg="#fee2e2", fg="#991b1b"
            )

        out = [
            "========================================================",
            " RESPUESTA Y EXPLICACIÓN (POR QUÉ)",
            "========================================================",
            f" {explicacion_porque}\n",
            "========================================================",
            f" TRAZA DE SUBMETAS — META: {meta_txt}",
            "========================================================\n",
            "1. BÚSQUEDA DE SUBMETAS Y JUSTIFICACIÓN:",
            traza
        ]

        if exito and cadena:
            out.append("\n2. CADENA DE REGLAS QUE JUSTIFICAN LA META:")
            out.append("   " + "\n   ".join(
                f"{idx}. {paso}" for idx, paso in enumerate(cadena, 1)
            ))

        self._escribir_widget(self.txt_atras, "\n".join(out))

        if hablar:
            self.ultimo_resumen_hablado = explicacion_porque
            self.voz.hablar(explicacion_porque, forzar=True)

    def _escribir_widget(self, widget, texto):
        widget.config(state="normal")
        widget.delete("1.0", tk.END)
        widget.insert("1.0", texto)
        widget.config(state="disabled")

    def _renderizar_arbol(self, dot, vroot):
        self.canvas.delete("all")
        self.tree_img = None
        self.last_png_path = None

        if dot is not None:
            try:
                temp_base = os.path.join(tempfile.gettempdir(), "arbol_semantico_ui")
                png_path = dot.render(temp_base, format="png", cleanup=True)
                self.last_png_path = png_path

                self.tree_img = tk.PhotoImage(file=png_path)
                self.canvas.create_image(15, 15, anchor="nw", image=self.tree_img)
                self.canvas.config(scrollregion=(0, 0, self.tree_img.width() + 30, self.tree_img.height() + 30))
                self.lbl_modo_grafico.config(text="Renderizado con Graphviz. Usa las barras o la rueda del ratón para desplazarte.")
                return
            except Exception:
                pass

        self.lbl_modo_grafico.config(text="Renderizado nativo en Canvas. Usa las barras o la rueda del ratón para desplazarte.")
        self._dibujar_arbol_nativo(vroot)

    def _dibujar_arbol_nativo(self, root_node):
        h_gap = 40
        v_gap = 56

        def measure(node):
            max_chars = max((len(line) for line in node.text_lines), default=8)
            node.w = max(125, max_chars * 8 + 28)
            node.h = max(38, len(node.text_lines) * 19 + 16)
            if not node.children:
                node.subtree_w = node.w
            elif len(node.children) == 1:
                measure(node.children[0])
                node.subtree_w = max(node.w, node.children[0].subtree_w)
            else:
                for c in node.children:
                    measure(c)
                total_c = sum(c.subtree_w for c in node.children) + h_gap * (len(node.children) - 1)
                node.subtree_w = max(node.w, total_c)

        def assign_pos(node, left_x, top_y):
            node.x = left_x + node.subtree_w / 2
            node.y = top_y
            if not node.children:
                return
            next_y = top_y + node.h + v_gap
            if len(node.children) == 1:
                c = node.children[0]
                assign_pos(c, node.x - c.subtree_w / 2, next_y)
            else:
                total_c = sum(c.subtree_w for c in node.children) + h_gap * (len(node.children) - 1)
                cur_x = node.x - total_c / 2
                for c in node.children:
                    assign_pos(c, cur_x, next_y)
                    cur_x += c.subtree_w + h_gap

        measure(root_node)
        assign_pos(root_node, 30, 25)

        bounds = [0, 0]

        def draw_edges(node):
            x1 = node.x
            y1 = node.y + node.h
            for c in node.children:
                x2 = c.x
                y2 = c.y
                color_line = "#64748b"
                if c.node_type == "closed":
                    color_line = "#dc2626"
                elif c.node_type == "open":
                    color_line = "#16a34a"

                self.canvas.create_line(x1, y1, x2, y2, fill=color_line, width=2, arrow=tk.LAST, arrowshape=(8, 10, 4))

                if c.edge_label:
                    mx = (x1 + x2) / 2
                    my = (y1 + y2) / 2
                    lbl_w = len(c.edge_label) * 7 + 10
                    self.canvas.create_rectangle(mx - lbl_w / 2, my - 9, mx + lbl_w / 2, my + 9, fill="#ffffff", outline="#cbd5e1")
                    self.canvas.create_text(mx, my, text=c.edge_label, font=("Consolas", 8, "bold"), fill="#334155")

                draw_edges(c)

        def draw_nodes(node):
            x_left = node.x - node.w / 2
            x_right = node.x + node.w / 2
            y_top = node.y
            y_bot = node.y + node.h

            bounds[0] = max(bounds[0], x_right + 40)
            bounds[1] = max(bounds[1], y_bot + 40)

            if node.node_type == "closed":
                fill_c, border_c, text_c = "#fef2f2", "#dc2626", "#b91c1c"
            elif node.node_type == "open":
                fill_c, border_c, text_c = "#f0fdf4", "#16a34a", "#15803d"
            elif node.node_type == "root":
                fill_c, border_c, text_c = "#eff6ff", "#1d4ed8", "#0f172a"
            else:
                fill_c, border_c, text_c = "#f8fafc", "#2563eb", "#0f172a"

            self.canvas.create_rectangle(x_left, y_top, x_right, y_bot, fill=fill_c, outline=border_c, width=2)
            self.canvas.create_text(node.x, (y_top + y_bot) / 2, text="\n".join(node.text_lines), font=("Consolas", 10, "bold" if node.node_type in ("closed", "open") else "normal"), fill=text_c, justify="center")

            for c in node.children:
                draw_nodes(c)

        draw_edges(root_node)
        draw_nodes(root_node)
        self.canvas.config(scrollregion=(0, 0, max(600, bounds[0]), max(400, bounds[1])))

    def guardar_png(self):
        if self.last_png_path and os.path.exists(self.last_png_path):
            destino = filedialog.asksaveasfilename(defaultextension=".png", filetypes=[("Imagen PNG", "*.png")], initialfile="arbol_semantico.png")
            if destino:
                shutil.copyfile(self.last_png_path, destino)
                messagebox.showinfo("Guardado", f"Imagen guardada en:\n{destino}")
            return

        destino = filedialog.asksaveasfilename(defaultextension=".ps", filetypes=[("PostScript Vectorial", "*.ps")], initialfile="arbol_semantico.ps")
        if destino:
            bbox = self.canvas.bbox("all") or (0, 0, 800, 600)
            self.canvas.postscript(file=destino, colormode="color", x=bbox[0], y=bbox[1], width=bbox[2] - bbox[0], height=bbox[3] - bbox[1])
            messagebox.showinfo("Guardado", f"Diagrama vectorial guardado en:\n{destino}")


if __name__ == "__main__":
    root = tk.Tk()
    app = SistemaExpertoApp(root)
    root.mainloop()