"""Lecture et génération des comptes rendus Word (.docx) pour MH2O."""
import io
import re
from copy import deepcopy

from docx import Document
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
from docx.shared import Pt, RGBColor


# ── Couleurs ──────────────────────────────────────────────────────────────────
BLEU_MH2O = RGBColor(0x0D, 0x1F, 0x3C)   # couleur texte standard MH2O
NOIR = RGBColor(0x00, 0x00, 0x00)


def _hex_to_rgb(hex_str):
    """Convertit '#RRGGBB' ou 'RRGGBB' en RGBColor."""
    h = hex_str.lstrip("#")
    return RGBColor(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _run_color(run):
    """Renvoie la RGBColor du run, ou None si non définie."""
    rpr = run._r.find(qn("w:rPr"))
    if rpr is None:
        return None
    color_el = rpr.find(qn("w:color"))
    if color_el is None:
        return None
    val = color_el.get(qn("w:val"))
    if val and val.lower() not in ("auto", "000000"):
        try:
            return _hex_to_rgb(val)
        except ValueError:
            return None
    return None


def _is_blue_run(run):
    """True si le run a une couleur bleue (toute teinte où B > R et B > G)."""
    rpr = run._r.find(qn("w:rPr"))
    if rpr is None:
        return False
    color_el = rpr.find(qn("w:color"))
    if color_el is None:
        return False
    val = color_el.get(qn("w:val"))
    if not val or val.lower() == "auto":
        return False
    try:
        h = val.lstrip("#")
        r = int(h[0:2], 16)
        g = int(h[2:4], 16)
        b = int(h[4:6], 16)
        return b > r and b > g
    except (ValueError, IndexError):
        return False


def _set_run_color(run, color: RGBColor):
    """Applique une couleur à un run existant."""
    rpr = run._r.find(qn("w:rPr"))
    if rpr is None:
        rpr = OxmlElement("w:rPr")
        run._r.insert(0, rpr)
    color_el = rpr.find(qn("w:color"))
    if color_el is None:
        color_el = OxmlElement("w:color")
        rpr.append(color_el)
    color_el.set(qn("w:val"), f"{color.red:02X}{color.green:02X}{color.blue:02X}")


def _bleuir_vers_noir(doc):
    """Convertit tous les runs en bleu en noir dans tout le document."""
    for para in doc.paragraphs:
        for run in para.runs:
            if _is_blue_run(run):
                _set_run_color(run, NOIR)
    # Tableaux éventuels
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for para in cell.paragraphs:
                    for run in para.runs:
                        if _is_blue_run(run):
                            _set_run_color(run, NOIR)


# ── Lecture du document ───────────────────────────────────────────────────────

def lister_sections(contenu_docx: bytes) -> list:
    """Renvoie la liste des sections détectées dans le document.

    Chaque section : {'index': int, 'titre': str, 'niveau': int, 'para_index': int}
    Une section = paragraphe de style Titre OU paragraphe entièrement en gras.
    """
    doc = Document(io.BytesIO(contenu_docx))
    sections = []
    for i, para in enumerate(doc.paragraphs):
        texte = para.text.strip()
        if not texte:
            continue
        est_titre = para.style.name.lower().startswith("heading")
        est_gras = all(run.bold for run in para.runs if run.text.strip())
        if est_titre or est_gras:
            niveau = 1
            if para.style.name.lower().startswith("heading"):
                try:
                    niveau = int(para.style.name.split()[-1])
                except (ValueError, IndexError):
                    niveau = 1
            sections.append({
                "index": len(sections),
                "titre": texte,
                "niveau": niveau,
                "para_index": i,
            })
    return sections


def extraire_texte(contenu_docx: bytes) -> str:
    """Extrait le texte brut du document Word."""
    doc = Document(io.BytesIO(contenu_docx))
    return "\n".join(p.text for p in doc.paragraphs)


# ── Génération du nouveau CR ──────────────────────────────────────────────────

def _mots_majuscules(texte: str) -> list:
    """Renvoie les mots entièrement en majuscules (noms d'entreprises)."""
    return re.findall(r'\b[A-Z]{2,}\b', texte)


def _ajouter_point(para_parent, texte: str, couleur: RGBColor):
    """Ajoute un nouveau paragraphe juste après para_parent avec le texte coloré.

    Les mots entièrement en majuscules (entreprises) sont mis en gras.
    """
    # Créer un nouveau paragraphe en copiant le format du précédent
    new_para = OxmlElement("w:p")
    # Copier les propriétés de paragraphe du parent si elles existent
    ppr = para_parent._p.find(qn("w:pPr"))
    if ppr is not None:
        new_para.append(deepcopy(ppr))

    # Découper le texte en tokens : mots majuscules et reste
    tokens = re.split(r'(\b[A-Z]{2,}\b)', texte)
    for token in tokens:
        if not token:
            continue
        run_el = OxmlElement("w:r")
        rpr_el = OxmlElement("w:rPr")

        # Couleur
        color_el = OxmlElement("w:color")
        color_el.set(qn("w:val"), f"{couleur.red:02X}{couleur.green:02X}{couleur.blue:02X}")
        rpr_el.append(color_el)

        # Gras pour les mots en majuscules (entreprises)
        if re.match(r'^[A-Z]{2,}$', token):
            bold_el = OxmlElement("w:b")
            rpr_el.append(bold_el)
            bold_el2 = OxmlElement("w:bCs")
            rpr_el.append(bold_el2)

        run_el.append(rpr_el)
        t_el = OxmlElement("w:t")
        t_el.text = token
        if token.startswith(" ") or token.endswith(" "):
            t_el.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        run_el.append(t_el)
        new_para.append(run_el)

    # Insérer après le paragraphe parent dans le body
    para_parent._p.addnext(new_para)
    return new_para


def generer_cr(
    contenu_base: bytes,
    ajouts: list,
    ancien_numero: int,
    nouveau_numero: int,
    couleur=None,
) -> tuple:
    """Génère un nouveau CR Word en partant du CR précédent.

    ajouts : liste de {'section_index': int, 'textes': [str]}
    couleur : chaîne hex '#RRGGBB' ou RGBColor ; None → bleu MH2O

    Retourne (bytes_docx, bilan_dict).
    """
    if couleur is None:
        rgb = BLEU_MH2O
    elif isinstance(couleur, RGBColor):
        rgb = couleur
    else:
        rgb = _hex_to_rgb(str(couleur))

    doc = Document(io.BytesIO(contenu_base))

    # 1. Convertir les anciens textes bleus en noir
    _bleuir_vers_noir(doc)

    # 2. Repérer les paragraphes de section (même logique que lister_sections)
    sections_para = []
    for i, para in enumerate(doc.paragraphs):
        texte = para.text.strip()
        if not texte:
            continue
        est_titre = para.style.name.lower().startswith("heading")
        est_gras = all(run.bold for run in para.runs if run.text.strip())
        if est_titre or est_gras:
            sections_para.append({"index": len(sections_para), "para": para, "para_index": i})

    # 3. Insérer les nouveaux points à la fin de la section concernée
    points_ajoutes = 0
    for ajout in ajouts:
        idx_section = ajout.get("section_index", 0)
        textes = ajout.get("textes", [])

        # Trouver le dernier paragraphe de cette section
        # = le paragraphe juste avant la section suivante (ou la fin du doc)
        para_ancre = None
        for s in sections_para:
            if s["index"] == idx_section:
                # Chercher le dernier para de cette section
                # (tous les paras entre ce titre et le titre suivant)
                debut = s["para_index"]
                fin = None
                for s2 in sections_para:
                    if s2["para_index"] > debut:
                        fin = s2["para_index"]
                        break
                # Le dernier para de la section
                paras = doc.paragraphs
                if fin is not None:
                    # Prendre le paragraphe non vide juste avant la section suivante
                    for pi in range(fin - 1, debut, -1):
                        if paras[pi].text.strip():
                            para_ancre = paras[pi]
                            break
                    if para_ancre is None:
                        para_ancre = paras[debut]  # fallback : juste après le titre
                else:
                    # Dernière section : insérer à la fin
                    for pi in range(len(paras) - 1, debut, -1):
                        if paras[pi].text.strip():
                            para_ancre = paras[pi]
                            break
                    if para_ancre is None:
                        para_ancre = paras[debut]
                break

        if para_ancre is None and sections_para:
            # Fallback : première section disponible
            para_ancre = sections_para[0]["para"]

        if para_ancre is None:
            # Pas de section du tout : insérer à la fin du doc
            paras = doc.paragraphs
            para_ancre = paras[-1] if paras else None

        if para_ancre is None:
            continue

        # Insérer les points en ordre inverse pour qu'ils apparaissent dans le bon ordre
        for texte in reversed(textes):
            _ajouter_point(para_ancre, texte, rgb)
            points_ajoutes += 1

    # 4. Remplacer l'ancien numéro de CR par le nouveau
    numeros_remplaces = 0
    patterns = [
        str(ancien_numero),
        f"{ancien_numero:03d}",
        f"n°{ancien_numero}",
        f"N°{ancien_numero}",
        f"CR {ancien_numero}",
        f"CR{ancien_numero}",
    ]
    for para in doc.paragraphs:
        for run in para.runs:
            for pat in patterns:
                if pat in run.text:
                    run.text = run.text.replace(pat, run.text.replace(pat,
                        pat.replace(str(ancien_numero), str(nouveau_numero))
                        .replace(f"{ancien_numero:03d}", f"{nouveau_numero:03d}")
                    ))
                    numeros_remplaces += 1

    # Méthode plus simple et fiable pour les numéros
    numeros_remplaces = 0
    for para in doc.paragraphs:
        for run in para.runs:
            ancien = run.text
            nouveau_texte = ancien
            # Remplacer le numéro paddé d'abord (priorité)
            ancien_pad = f"{ancien_numero:03d}"
            nouveau_pad = f"{nouveau_numero:03d}"
            if ancien_pad in nouveau_texte:
                nouveau_texte = nouveau_texte.replace(ancien_pad, nouveau_pad)
                numeros_remplaces += 1
            # Puis le numéro brut
            elif str(ancien_numero) in nouveau_texte:
                nouveau_texte = nouveau_texte.replace(str(ancien_numero), str(nouveau_numero))
                numeros_remplaces += 1
            if nouveau_texte != ancien:
                run.text = nouveau_texte

    # 5. Sauvegarder en mémoire
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue(), {
        "points_ajoutes": points_ajoutes,
        "numeros_remplaces": numeros_remplaces,
    }
