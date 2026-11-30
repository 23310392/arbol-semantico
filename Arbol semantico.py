import re
import copy
import graphviz # Requiere: pip install graphviz

# ==========================================
# 1. DEFINICIÓN DE FÓRMULAS Y CONECTIVOS
# ==========================================
class Formula:
    def __init__(self, op_type, left=None, right=None, atom=None):
        self.type = op_type
        self.left = left
        self.right = right
        self.atom = atom
        self.applied = False

    def __str__(self):
        if self.type == 'ATOM': return self.atom
        elif self.type == 'NOT': return f"¬{self.left}"
        elif self.type == 'AND': return f"({self.left} ∧ {self.right})"
        elif self.type == 'OR': return f"({self.left} ∨ {self.right})"
        elif self.type == 'IMP': return f"({self.left} → {self.right})"
        elif self.type == 'IFF': return f"({self.left} ↔ {self.right})"
        return ""

def Atom(name): return Formula('ATOM', atom=name)
def Not(child): return Formula('NOT', left=child)
def And(left, right): return Formula('AND', left=left, right=right)
def Or(left, right): return Formula('OR', left=left, right=right)
def Imp(left, right): return Formula('IMP', left=left, right=right)
def Iff(left, right): return Formula('IFF', left=left, right=right)

# ==========================================
# 2. VARIABLES GLOBALES DE GRAPHVIZ
# ==========================================
dot = None
node_counter = 0

def inicializar_grafico():
    global dot, node_counter
    dot = graphviz.Digraph(comment='Tableau Semantico')
    dot.attr('graph', dpi='150', bgcolor='#1e1e1e', fontname='Consolas') 
    dot.attr('node', fontname='Consolas', shape='box', style='filled', fillcolor='#252526', fontcolor='white', color='#007acc')
    dot.attr('edge', color='#858585')
    node_counter = 0

# ==========================================
# 3. VALIDADOR GRAMATICAL Y NLP
# ==========================================
def validar_gramatica(oracion):
    alertas = []
    texto_limpio = re.sub(r'[^\w\s]', '', oracion.lower())
    palabras = texto_limpio.split()
    auxiliares_estar = ["estoy", "estas", "estás", "esta", "está", "estamos", "estan", "están", "sigo", "anda"]
    
    for i, palabra in enumerate(palabras):
        if palabra.endswith("ando") or palabra.endswith("iendo"):
            if i == 0 or (palabras[i-1] not in auxiliares_estar and palabras[i-1] != "no"):
                alertas.append(f"⚠ Posible error sintáctico: Falta un verbo auxiliar antes de '{palabra}'.")
    
    if oracion.lower().startswith("si ") and " entonces " not in oracion.lower():
        alertas.append("⚠ Detecté un 'Si...' pero falta la palabra 'entonces'.")

    return alertas

atom_dict = {}
letter_pool = "pqrstuvwxyzabcdefghijklmno"
pool_idx = 0

def get_atom(phrase):
    global pool_idx, atom_dict
    phrase = phrase.strip().lower()
    phrase = re.sub(r'[^\w\s]', '', phrase)
    
    is_negated = False
    if phrase.startswith("no "):
        is_negated = True
        phrase = phrase[3:].strip()
        
    if phrase not in atom_dict:
        atom_dict[phrase] = letter_pool[pool_idx]
        pool_idx += 1
        
    letter = atom_dict[phrase]
    return Not(Atom(letter)) if is_negated else Atom(letter)

def parse_sentence(sentence):
    sentence = sentence.strip().lower().replace(",", "")
    if sentence.startswith("si ") and " entonces " in sentence:
        parts = sentence[3:].split(" entonces ", 1)
        return Imp(parse_sentence(parts[0]), parse_sentence(parts[1]))
    if " si y solo si " in sentence:
        parts = sentence.split(" si y solo si ", 1)
        return Iff(parse_sentence(parts[0]), parse_sentence(parts[1]))
    if " o " in sentence:
        parts = sentence.split(" o ", 1)
        return Or(parse_sentence(parts[0]), parse_sentence(parts[1]))
    if " y " in sentence:
        parts = sentence.split(" y ", 1)
        return And(parse_sentence(parts[0]), parse_sentence(parts[1]))
        
    return get_atom(sentence)

# ==========================================
# 4. ÁRBOL SEMÁNTICO Y REGLAS DE EXPANSIÓN
# ==========================================
class Branch:
    def __init__(self, formulas, parent_id=None, new_formulas=None):
        global dot, node_counter
        self.formulas = formulas
        self.closed = False
        self.id = str(node_counter)
        node_counter += 1
        
        # Dibujar en Graphviz
        if dot is not None:
            disp = formulas if new_formulas is None else new_formulas
            label = "\n".join([str(f) for f in disp])
            dot.node(self.id, label)
            if parent_id is not None:
                dot.edge(parent_id, self.id)

    def check_contradiction(self):
        global dot, node_counter
        atoms = [f.atom for f in self.formulas if f.type == 'ATOM']
        negated = [f.left.atom for f in self.formulas if f.type == 'NOT' and f.left.type == 'ATOM']
        for atom in atoms:
            if atom in negated:
                self.closed = True
                if dot is not None:
                    x_id = str(node_counter)
                    node_counter += 1
                    dot.node(x_id, f"✕\n({atom} y ¬{atom})", shape='none', fontcolor='#ff4d4d')
                    dot.edge(self.id, x_id, color='#ff4d4d', style='bold')
                break

def expand_tree(branches):
    changed = True
    while changed:
        changed = False
        for branch in list(branches):
            if branch.closed:
                continue

            for f in branch.formulas:
                if f.applied or f.type == 'ATOM' or (f.type == 'NOT' and f.left.type == 'ATOM'):
                    continue

                f.applied = True
                changed = True

                # Reglas sin bifurcación
                if f.type == 'AND':
                    nuevas = [f.left, f.right]
                    branches.append(Branch(branch.formulas + nuevas, parent_id=branch.id, new_formulas=nuevas))
                    branches.remove(branch)
                    break
                elif f.type == 'NOT' and f.left.type == 'OR':
                    nuevas = [Not(f.left.left), Not(f.left.right)]
                    branches.append(Branch(branch.formulas + nuevas, parent_id=branch.id, new_formulas=nuevas))
                    branches.remove(branch)
                    break
                elif f.type == 'NOT' and f.left.type == 'IMP':
                    nuevas = [f.left.left, Not(f.left.right)]
                    branches.append(Branch(branch.formulas + nuevas, parent_id=branch.id, new_formulas=nuevas))
                    branches.remove(branch)
                    break
                elif f.type == 'NOT' and f.left.type == 'NOT':
                    nuevas = [f.left.left]
                    branches.append(Branch(branch.formulas + nuevas, parent_id=branch.id, new_formulas=nuevas))
                    branches.remove(branch)
                    break
                
                # Reglas con bifurcación
                else:
                    if f.type == 'OR':
                        b1 = Branch(branch.formulas + [f.left], parent_id=branch.id, new_formulas=[f.left])
                        b2 = Branch(branch.formulas + [f.right], parent_id=branch.id, new_formulas=[f.right])
                    elif f.type == 'IMP':
                        b1 = Branch(branch.formulas + [Not(f.left)], parent_id=branch.id, new_formulas=[Not(f.left)])
                        b2 = Branch(branch.formulas + [f.right], parent_id=branch.id, new_formulas=[f.right])
                    elif f.type == 'IFF':
                        b1 = Branch(branch.formulas + [f.left, f.right], parent_id=branch.id, new_formulas=[f.left, f.right])
                        b2 = Branch(branch.formulas + [Not(f.left), Not(f.right)], parent_id=branch.id, new_formulas=[Not(f.left), Not(f.right)])
                    elif f.type == 'NOT' and f.left.type == 'AND':
                        b1 = Branch(branch.formulas + [Not(f.left.left)], parent_id=branch.id, new_formulas=[Not(f.left.left)])
                        b2 = Branch(branch.formulas + [Not(f.left.right)], parent_id=branch.id, new_formulas=[Not(f.left.right)])
                    elif f.type == 'NOT' and f.left.type == 'IFF':
                        b1 = Branch(branch.formulas + [f.left.left, Not(f.left.right)], parent_id=branch.id, new_formulas=[f.left.left, Not(f.left.right)])
                        b2 = Branch(branch.formulas + [Not(f.left.left), f.left.right], parent_id=branch.id, new_formulas=[Not(f.left.left), f.left.right])
                    
                    branches.extend([b1, b2])
                    branches.remove(branch)
                    break 
            
            if changed:
                break
        
        for b in branches:
            if not b.closed:
                b.check_contradiction()

# ==========================================
# 5. BUCLE PRINCIPAL DE INTERFAZ
# ==========================================
if __name__ == "__main__":
    print("="*60)
    print(" MOTOR DE INFERENCIA // TABLEAU SEMÁNTICO (CON GRAPHVIZ)")
    print("="*60)
    
    while True:
        atom_dict.clear()
        pool_idx = 0
        input_texts = []
        inicializar_grafico()
        
        print("\n[ NUEVA BASE DE CONOCIMIENTO ]")
        print("Ingresa tus reglas y hechos. Presiona ENTER en blanco para calcular.")
        print("Escribe 'salir' para cerrar el programa.\n")
        
        contador = 1
        while True:
            linea = input(f"Regla/Hecho {contador}: ").strip()
            
            if linea.lower() in ['salir', 'exit']:
                print("\nCerrando el motor de inferencia. ¡Hasta luego!")
                exit()
            if linea == "":
                break
                
            alertas = validar_gramatica(linea)
            if alertas:
                for alerta in alertas:
                    print(f"   {alerta}")
                corregir = input("   ¿Deseas corregirla? (s/n): ").strip().lower()
                if corregir == 's':
                    continue
                
            input_texts.append(linea)
            contador += 1
            
        if not input_texts:
            continue

        formulas_logicas = [parse_sentence(txt) for txt in input_texts]

        print("\n--- EXTRACTOR DE ÁTOMOS ---")
        for frase, letra in atom_dict.items():
            print(f"  {letra} : {frase}")

        print("\n--- TRADUCTOR A FÓRMULAS ---")
        for i, f in enumerate(formulas_logicas, 1):
            print(f"  R{i}: {f}")

        print("\n--- CONSTRUYENDO ÁRBOL SEMÁNTICO ---")
        tree = [Branch(formulas_logicas)]
        expand_tree(tree)

        # Marcar visualmente en el gráfico las ramas que sobrevivieron
        open_branches = 0
        for i, b in enumerate(tree, 1):
            if not b.closed:
                open_branches += 1
                x_id = str(node_counter)
                node_counter += 1
                dot.node(x_id, "✓ Modelo\nSatisfacible", shape='none', fontcolor='#4dff4d')
                dot.edge(b.id, x_id, color='#4dff4d', style='bold')

        # Renderizar archivo Graphviz
        archivo_salida = 'arbol_semantico'
        dot.render(archivo_salida, format='png', view=False)
        print(f"\n[+] Gráfico generado: {archivo_salida}.png y {archivo_salida}.dot")

        print("\n--- REPORTE DE MODELOS (RAMAS) ---")
        for i, branch in enumerate(tree, 1):
            if branch.closed:
                print(f"Rama {i}: [✕] CERRADA")
            else:
                print(f"Rama {i}: [✓] ABIERTA")
                impresos = set()
                for f in branch.formulas:
                    if f.type == 'ATOM' and f.atom not in impresos:
                        frase = list(atom_dict.keys())[list(atom_dict.values()).index(f.atom)]
                        print(f"    * {f.atom} = Verdadero ({frase})")
                        impresos.add(f.atom)
                    elif f.type == 'NOT' and f.left.type == 'ATOM' and f.left.atom not in impresos:
                        frase = list(atom_dict.keys())[list(atom_dict.values()).index(f.left.atom)]
                        print(f"    * {f.left.atom} = Falso ({frase})")
                        impresos.add(f.left.atom)
                print("")

        print("="*60)
        if open_branches == 0:
            print("RESULTADO: La base de conocimiento es INCONSISTENTE ∅.")
        else:
            print("RESULTADO: Sistema SATISFACIBLE.")
        print("="*60)
        
        input("\n[ Presiona ENTER para ingresar un nuevo problema o CTRL+C para salir ]")