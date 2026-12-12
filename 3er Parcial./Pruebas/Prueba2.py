import os
import re
import copy
import shutil
import tempfile
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

try:
    import graphviz
    HAS_GRAPHVIZ = True
except ImportError:
    HAS_GRAPHVIZ = False


# ==========================================
# 1. DEFINICIÓN DE FÓRMULAS LÓGICAS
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


# ==========================================
# 2. NODO VISUAL PARA DIBUJO NATIVO
# ==========================================
class VisualNode:
    def __init__(self, text_lines, node_type="step", edge_label=""):
        self.text_lines = text_lines
        self.node_type = node_type  # 'root', 'step', 'closed', 'open'
        self.edge_label = edge_label
        self.children = []
        self.w = 0
        self.h = 0
        self.subtree_w = 0
        self.x = 0
        self.y = 0


# ==========================================
# 3. VALIDADOR GRAMATICAL Y PARSER NLP
# ==========================================
def validar_gramatica_lineas(lineas):
    """Detecta falta de verbos auxiliares o conectores incompletos."""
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


def procesar_base_conocimiento(lineas):
    """Extrae átomos, traduce reglas y construye el árbol semántico."""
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

                # Reglas que NO bifurcan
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

                # Reglas que SÍ bifurcan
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

    return atom_display, formulas, branches, pasos, dot, root.vnode


# ==========================================
# 4. INTERFAZ GRÁFICA (TKINTER)
# ==========================================
class SistemaExpertoApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Sistema Experto // Árbol Semántico (Tableau)")
        self.root.geometry("1220x760")
        self.root.minsize(980, 640)
        self.root.configure(bg="#f1f5f9")

        self.tree_img = None
        self.last_png_path = None

        self._configurar_estilos()
        self._construir_ui()
        self.cargar_ejemplo_video()

    def _configurar_estilos(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TFrame", background="#f1f5f9")
        style.configure("TLabel", background="#f1f5f9", foreground="#0f172a", font=("Segoe UI", 10))
        style.configure("Treeview", font=("Consolas", 10), rowheight=24)
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"), background="#e2e8f0", foreground="#0f172a")

    def _construir_ui(self):
        header = tk.Frame(self.root, bg="#1e293b", height=54)
        header.pack(fill="x")
        header.pack_propagate(False)

        tk.Label(header, text="  Motor de Inferencia Lógica — Árbol Semántico", bg="#1e293b", fg="#ffffff", font=("Segoe UI", 13, "bold")).pack(side="left", padx=12)

        btn_frame = tk.Frame(header, bg="#1e293b")
        btn_frame.pack(side="right", padx=12)

        tk.Button(btn_frame, text="Ejemplo del Video", command=self.cargar_ejemplo_video, bg="#334155", fg="white", relief="flat", padx=10, pady=4, cursor="hand2").pack(side="left", padx=4)
        tk.Button(btn_frame, text="Ejemplo Inconsistente", command=self.cargar_ejemplo_inconsistente, bg="#334155", fg="white", relief="flat", padx=10, pady=4, cursor="hand2").pack(side="left", padx=4)
        tk.Button(btn_frame, text="Limpiar Todo", command=self.limpiar_todo, bg="#475569", fg="white", relief="flat", padx=10, pady=4, cursor="hand2").pack(side="left", padx=4)

        main_pane = tk.PanedWindow(self.root, orient="horizontal", bg="#cbd5e1", sashwidth=5)
        main_pane.pack(fill="both", expand=True, padx=10, pady=10)

        # PANEL IZQUIERDO
        left_panel = tk.Frame(main_pane, bg="#f1f5f9", width=470)
        main_pane.add(left_panel, minsize=400)

        card_input = tk.Frame(left_panel, bg="#ffffff", bd=1, relief="solid")
        card_input.pack(fill="x", pady=(0, 8))

        tk.Label(card_input, text="1. Base de Conocimiento (una regla o hecho por línea)", bg="#ffffff", fg="#1e293b", font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=10, pady=(8, 2))
        tk.Label(card_input, text="Conectores soportados: «y», «o», «no», «si... entonces», «si y solo si»", bg="#ffffff", fg="#64748b", font=("Segoe UI", 8)).pack(anchor="w", padx=10, pady=(0, 4))

        self.txt_reglas = tk.Text(card_input, height=6, font=("Segoe UI", 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, padx=6, pady=6)
        self.txt_reglas.pack(fill="x", padx=10, pady=4)

        action_bar = tk.Frame(card_input, bg="#ffffff")
        action_bar.pack(fill="x", padx=10, pady=(4, 10))

        tk.Button(action_bar, text="▶ Evaluar y Construir Árbol", command=self.evaluar, bg="#2563eb", fg="white", font=("Segoe UI", 10, "bold"), relief="flat", padx=14, pady=6, cursor="hand2").pack(side="left")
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
        main_pane.add(right_panel, minsize=500)

        self.banner_resultado = tk.Label(right_panel, text="Presiona 'Evaluar y Construir Árbol' para iniciar.", bg="#e2e8f0", fg="#1e293b", font=("Segoe UI", 11, "bold"), pady=10, padx=12, anchor="w")
        self.banner_resultado.pack(fill="x", pady=(0, 8))

        self.notebook = ttk.Notebook(right_panel)
        self.notebook.pack(fill="both", expand=True)

        tab_grafico = tk.Frame(self.notebook, bg="#ffffff")
        self.notebook.add(tab_grafico, text="  4. Árbol Semántico (Visual)  ")

        toolbar_graph = tk.Frame(tab_grafico, bg="#f8fafc", height=34)
        toolbar_graph.pack(fill="x")
        self.lbl_modo_grafico = tk.Label(toolbar_graph, text="Usa las barras o la rueda del ratón para desplazarte por el árbol.", bg="#f8fafc", fg="#64748b", font=("Segoe UI", 8))
        self.lbl_modo_grafico.pack(side="left", padx=10, pady=6)
        tk.Button(toolbar_graph, text="Guardar PNG...", command=self.guardar_png, bg="#e2e8f0", fg="#0f172a", font=("Segoe UI", 8, "bold"), relief="flat", padx=8, pady=2, cursor="hand2").pack(side="right", padx=10, pady=4)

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

        tab_modelos = tk.Frame(self.notebook, bg="#ffffff")
        self.notebook.add(tab_modelos, text="  5. Modelos y Paso a Paso  ")

        self.txt_reporte = tk.Text(tab_modelos, font=("Consolas", 10), bg="#ffffff", fg="#0f172a", relief="flat", padx=12, pady=12, state="disabled")
        self.txt_reporte.pack(fill="both", expand=True)

    # ==========================================
    # ACCIONES DE LA INTERFAZ
    # ==========================================
    def cargar_ejemplo_video(self):
        self.txt_reglas.delete("1.0", tk.END)
        ejemplo = "\n".join([
            "Si es de día, entonces voy a trabajar",
            "Si llueve, entonces no voy a trabajar",
            "Es de día"
        ])
        self.txt_reglas.insert("1.0", ejemplo)
        self.evaluar()

    def cargar_ejemplo_inconsistente(self):
        self.txt_reglas.delete("1.0", tk.END)
        ejemplo = "\n".join([
            "Si hace calor, entonces voy a la playa",
            "Hace calor",
            "No voy a la playa"
        ])
        self.txt_reglas.insert("1.0", ejemplo)
        self.evaluar()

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
        self.banner_resultado.config(text="Base de conocimiento limpia. Ingresa nuevas reglas.", bg="#e2e8f0", fg="#1e293b")
        self._escribir_reporte("")

    def _obtener_lineas(self):
        raw = self.txt_reglas.get("1.0", tk.END)
        return [l.strip() for l in raw.splitlines() if l.strip()]

    def solo_validar_gramatica(self):
        lineas = self._obtener_lineas()
        if not lineas:
            messagebox.showinfo("Validación", "Escribe al menos una regla o hecho primero.")
            return
        alertas = validar_gramatica_lineas(lineas)
        if alertas:
            self.lbl_alerta.config(text="⚠ Advertencia sintáctica:\n" + "\n".join(alertas))
            self.lbl_alerta.pack(fill="x", pady=(0, 8), after=self.txt_reglas.master)
        else:
            self.lbl_alerta.pack_forget()
            messagebox.showinfo("Validación", "✓ No se detectaron errores de conectores ni verbos auxiliares.")

    def evaluar(self):
        lineas = self._obtener_lineas()
        if not lineas:
            messagebox.showwarning("Entrada vacía", "Por favor ingresa al menos una regla o hecho.")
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
            atom_display, formulas, branches, pasos, dot, vroot = procesar_base_conocimiento(lineas)
        except Exception as e:
            messagebox.showerror("Error al procesar", f"Ocurrió un error al analizar las reglas:\n{e}")
            return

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

        for idx, b in enumerate(branches, 1):
            if b.closed:
                lineas_rep.append(f"Rama {idx}: [✕] CERRADA — Contradicción ({b.contradiction})\n")
            else:
                lineas_rep.append(f"Rama {idx}: [✓] ABIERTA — Condiciones en las que todo se cumple:")
                vistos = set()
                for f in b.formulas:
                    if f.type == 'ATOM' and f.atom not in vistos:
                        lineas_rep.append(f"    * {f.atom} = V  ({atom_display[f.atom]})")
                        vistos.add(f.atom)
                    elif f.type == 'NOT' and f.left.type == 'ATOM' and f.left.atom not in vistos:
                        lineas_rep.append(f"    * {f.left.atom} = F  (no {atom_display[f.left.atom]})")
                        vistos.add(f.left.atom)
                for letra, desc in atom_display.items():
                    if letra not in vistos:
                        lineas_rep.append(f"    * {letra} = Libre (V o F)  ({desc})")
                lineas_rep.append("")

        self._escribir_reporte("\n".join(lineas_rep))

        if len(ramas_abiertas) == 0:
            self.banner_resultado.config(text="✕ RESULTADO: La base de conocimiento es INCONSISTENTE (∅) — Todas las ramas cerraron.", bg="#fee2e2", fg="#991b1b")
        else:
            self.banner_resultado.config(text=f"✓ RESULTADO: Base SATISFACIBLE — {len(ramas_abiertas)} rama(s) abierta(s), {len(ramas_cerradas)} cerrada(s).", bg="#dcfce7", fg="#166534")

        self._renderizar_arbol(dot, vroot)

    def _escribir_reporte(self, texto):
        self.txt_reporte.config(state="normal")
        self.txt_reporte.delete("1.0", tk.END)
        self.txt_reporte.insert("1.0", texto)
        self.txt_reporte.config(state="disabled")

    def _renderizar_arbol(self, dot, vroot):
        self.canvas.delete("all")
        self.tree_img = None
        self.last_png_path = None

        # Intentar primero con Graphviz si el ejecutable 'dot' está en el sistema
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

        # Respaldo automático: Renderizado gráfico nativo en Canvas (sin dependencias externas)
        self.lbl_modo_grafico.config(text="Renderizado nativo en Canvas (sin requerir dot.exe). Usa la rueda del ratón para desplazarte.")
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

        # Si se usó el renderizado nativo, guardar el lienzo en PostScript (.ps)
        destino = filedialog.asksaveasfilename(defaultextension=".ps", filetypes=[("PostScript Vectorial", "*.ps")], initialfile="arbol_semantico.ps")
        if destino:
            bbox = self.canvas.bbox("all") or (0, 0, 800, 600)
            self.canvas.postscript(file=destino, colormode="color", x=bbox[0], y=bbox[1], width=bbox[2] - bbox[0], height=bbox[3] - bbox[1])
            messagebox.showinfo("Guardado", f"Diagrama vectorial guardado en:\n{destino}")


if __name__ == "__main__":
    root = tk.Tk()
    app = SistemaExpertoApp(root)
    root.mainloop()