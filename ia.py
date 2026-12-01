"""Reformulation des notes brutes en points de CR, avec l'API Claude.

Sans clé d'API, l'appli fonctionne en « mode démo » : elle remet seulement
les notes en forme (majuscule, point final), sans IA.
"""
import config
from config import MODELE_IA

CONSIGNES = """Tu es rédacteur de comptes rendus de réunion de chantier pour MH2O, \
un bureau de maîtrise d'œuvre d'exécution et d'OPC.

On te donne des notes brutes prises en réunion et la liste des sections du CR. \
Pour chaque point des notes, tu dois :
1. Rédiger une phrase claire et factuelle, au présent ou au futur ;
2. Indiquer à quelle section du CR il appartient, en choisissant le titre le plus proche dans la liste fournie ;
3. Répondre au format exact : [INDEX_SECTION] texte du point

Règles :
- style professionnel, neutre, impersonnel, comme dans un CR de chantier ;
- précise qui doit faire quoi et pour quand si les notes le disent ;
- développe les abréviations courantes du BTP (exe → exécution, sem pro → semaine prochaine, pb → problème…) ;
- n'invente AUCUNE information : pas de date, de nom ou de chiffre absents des notes ;
- garde les noms, dates, niveaux et références tels quels ;
- traite TOUTES les notes du début à la fin sans en oublier.

Format de réponse (un point par ligne, rien d'autre) :
[0] Texte du premier point.
[2] Texte du deuxième point.
[0] Texte du troisième point."""


def cle_api():
    return config.secret("ANTHROPIC_API_KEY")


def mode_demo():
    return not cle_api()


def _mise_en_forme_simple(notes):
    points = []
    for ligne in notes.splitlines():
        ligne = ligne.strip(" -•*\t")
        if not ligne:
            continue
        ligne = ligne[0].upper() + ligne[1:]
        if ligne[-1] not in ".!?":
            ligne += "."
        points.append(ligne)
    return points


def reformuler(notes, section=""):
    """Renvoie une liste de points rédigés (mode sans sections)."""
    if not notes.strip():
        return []
    cle = cle_api()
    if not cle:
        return _mise_en_forme_simple(notes)

    import anthropic

    client = anthropic.Anthropic(api_key=cle)
    message = client.messages.create(
        model=MODELE_IA,
        max_tokens=4000,
        system=CONSIGNES,
        messages=[
            {
                "role": "user",
                "content": f"Section du CR : {section or 'non précisée'}\n\nNotes brutes (traiter INTÉGRALEMENT du début à la fin) :\n{notes}",
            }
        ],
    )
    texte = "".join(bloc.text for bloc in message.content if getattr(bloc, "type", "") == "text")
    return [ligne.strip(" -•*\t") for ligne in texte.splitlines() if ligne.strip(" -•*\t")]


def reformuler_avec_sections(notes, sections):
    """Reformule les notes et affecte chaque point à la bonne section.

    sections : liste de {'index': int, 'titre': str, 'niveau': int}
    Renvoie une liste de {'section_index': int, 'texte': str}
    """
    if not notes.strip():
        return []
    cle = cle_api()
    if not cle:
        # mode démo : tout dans la première section
        points = _mise_en_forme_simple(notes)
        return [{"section_index": 0, "texte": p} for p in points]

    import anthropic

    liste_sections = "\n".join(
        f"[{s['index']}] {s['titre']}" for s in sections
    )

    client = anthropic.Anthropic(api_key=cle)
    message = client.messages.create(
        model=MODELE_IA,
        max_tokens=4000,
        system=CONSIGNES,
        messages=[
            {
                "role": "user",
                "content": (
                    f"Sections disponibles dans le CR :\n{liste_sections}\n\n"
                    f"Notes brutes (traiter INTÉGRALEMENT du début à la fin) :\n{notes}"
                ),
            }
        ],
    )
    texte = "".join(bloc.text for bloc in message.content if getattr(bloc, "type", "") == "text")

    resultats = []
    indices_valides = {s["index"] for s in sections}
    for ligne in texte.splitlines():
        ligne = ligne.strip()
        if not ligne:
            continue
        import re
        m = re.match(r"^\[(\d+)\]\s*(.+)$", ligne)
        if m:
            idx = int(m.group(1))
            texte_point = m.group(2).strip()
            # Si l'index n'existe pas, on met dans la première section
            if idx not in indices_valides:
                idx = sections[0]["index"] if sections else 0
            resultats.append({"section_index": idx, "texte": texte_point})
        else:
            # Ligne sans index : on ajoute à la dernière section utilisée ou la première
            last_idx = resultats[-1]["section_index"] if resultats else (sections[0]["index"] if sections else 0)
            resultats.append({"section_index": last_idx, "texte": ligne})

    return resultats
