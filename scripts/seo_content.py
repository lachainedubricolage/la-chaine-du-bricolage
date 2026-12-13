"""SEO presentation built solely from public video metadata; never generates technical facts."""
from __future__ import annotations

import html
import re
import unicodedata

TOPICS = {
    'Chauffage': ('chauffage', 'Radiateurs, chauffe-eau et chauffage : retrouver les vidéos de la chaîne sur ces sujets.'),
    'Plomberie': ('plomberie', 'Plomberie sanitaire, raccords, multicouche et évacuations : parcourir les tutoriels disponibles.'),
    'Électricité': ('electricite', 'Électricité et équipements : retrouver les démonstrations de la chaîne et les consignes des auteurs.'),
    'Rénovation': ('renovation', 'Rénovation et aménagement : parcourir les vidéos publiées par La chaîne du bricolage.'),
    'Tests & outillage': ('tests-outillage', 'Tests et présentations d’outillage à main ou électroportatif, selon les publications de la chaîne.'),
    'Conseils & astuces': ('conseils-astuces', 'Astuces et conseils bricolage : retrouver les publications de la chaîne dans cette rubrique.'),
}
_STOP = {'avec','sans','pour','dans','vous','nous','votre','vos','des','les','une','sur','par','diy','shorts','short','bricolage','astuce','renovation','video','cette','comment','faire','tuto','test','chaine','lidl','plus','tout','tous','bien'}

def topic_slug(category: str) -> str:
    return TOPICS.get(category, TOPICS['Conseils & astuces'])[0]

def seo_title(v: dict) -> str:
    """Reuse the title written by the creator when the description explicitly supplies it."""
    raw = str(v.get('title') or 'Tutoriel de bricolage').strip()
    description = v.get('description') or ''
    m = re.search(r'(?im)^\s*Titre\s*:\s*(?:\n\s*)?([^\n]{12,130})\s*$', description)
    if m and not m.group(1).strip().lower().startswith('description'):
        return m.group(1).strip(' -:')
    clean = re.sub(r'(?<!\w)#[\w-]+', '', raw)
    clean = re.sub(r'\s+', ' ', clean).strip(' -|:')
    return clean[:125] or raw[:125]

def seo_summary(v: dict) -> str:
    description = (v.get('description') or '').strip()
    chunks = re.split(r'\n\s*\n', description)
    for chunk in chunks:
        line = re.sub(r'\s+', ' ', chunk).strip()
        if not 55 <= len(line) <= 600:
            continue
        if re.search(r'(?i)^(titre|description|lien|contact|abonne|https?://)',line):
            continue
        if 'https://' in line or 'http://' in line:
            continue
        if re.search(r'(?i)(abonnez-vous|abonne-toi|lien en description)',line):
            continue
        return line[:250].rsplit(' ',1)[0]+'…' if len(line)>250 else line
    return 'Regardez la vidéo « '+seo_title(v)+' » sur La chaîne du bricolage : présentation, démonstration et informations publiées par son auteur.'

def documented_points(description: str) -> list[str]:
    """Only bullets explicitly present in the creator's original description."""
    out = []
    for line in (description or '').splitlines():
        m = re.match(r'^\s*(?:✅|☑️?|✔️?|🔹|•|➤|\d{1,2}[.)])\s*(.{8,170})\s*$', line)
        if not m:
            continue
        body = m.group(1).strip().rstrip(' .')
        if re.search(r'(?i)(https?://|abonnez|abonne-toi|commentaire|lien|pouce bleu|promo|chaine youtube|partag)',body):
            continue
        if len(body) > 140:
            continue
        if body not in out:
            out.append(body)
        if len(out) >= 9:
            break
    return out if len(out) >= 2 else []

def chapters(description: str, video_id: str) -> list[dict]:
    """Timestamps copied from descriptions, never inferred from the video."""
    result = []
    for line in (description or '').splitlines():
        m = re.match(r'^\s*[-•]?\s*((?:\d{1,2}:)?\d{1,2}:\d{2})\s+[-–—]?[ ]*(.{3,120})\s*$',line)
        if not m:
            continue
        raw, label = m.groups()
        parts = [int(x) for x in raw.split(':')]
        if any(x>59 for x in parts[-2:]):
            continue
        seconds = sum(x*mult for x,mult in zip(reversed(parts),(1,60,3600)))
        if any(p['start']==seconds for p in result):
            continue
        result.append({'start':seconds,'stamp':raw,'label':label.strip(),'url':f'https://www.youtube.com/watch?v={video_id}&t={seconds}s'})
        if len(result) >= 35:
            break
    return result if len(result)>1 else []

def video_reference(description: str, current_id: str, catalog: list[dict]) -> dict | None:
    """Return a linked long video only when the Short description explicitly says full video."""
    if not re.search(r'(?i)vid[eé]o\s+compl[eè]te',description or ''):
        return None
    ids = set(v['id'] for v in catalog)
    for match in re.finditer(r'(?:youtu\.be/|youtube\.com/watch\?v=)([A-Za-z0-9_-]{11})', description):
        video_id = match.group(1)
        if video_id in ids and video_id != current_id:
            return next(v for v in catalog if v['id']==video_id)
    return None

def _tokens(v: dict) -> set[str]:
    text = str(v.get('title') or '')+' '+str(v.get('description') or '')[:160]
    text = unicodedata.normalize('NFKD', text)
    text = ''.join(c for c in text if not unicodedata.combining(c)).lower()
    return {w for w in re.findall(r'[a-z0-9]{4,}', text) if w not in _STOP}

def related_videos(video: dict, catalog: list[dict], limit: int=4) -> list[dict]:
    reference_tokens = _tokens(video)
    ranked=[]
    for candidate in catalog:
        if candidate['id']==video['id']:
            continue
        overlap=len(reference_tokens & _tokens(candidate))
        score=(6 if candidate.get('category')==video.get('category') else 0) + 2*min(overlap,6)
        if video.get('short') and not candidate.get('short') and overlap>0:
            score+=3
        if score:
            ranked.append((-score, candidate.get('published',''),candidate))
    ranked.sort(key=lambda v:v[1],reverse=True)
    ranked.sort(key=lambda v:v[0])
    return [row[2] for row in ranked[:limit]]

def html_list(items: list[str], class_name: str) -> str:
    return f'<ul class="{class_name}">'+''.join('<li>'+html.escape(v,quote=True)+'</li>' for v in items)+'</ul>'


# V4 : termes réellement publiés et questions fondées sur les vidéos identifiées.
# Ne pas créer automatiquement de conseils techniques ni de faux chapitres.

def video_hashtags(video: dict, limit: int = 8) -> list[str]:
    """Hashtags effectivement présents dans le titre ou la description YouTube."""
    source = str(video.get('title') or '') + '\n' + str(video.get('description') or '')
    found, seen = [], set()
    for tag in re.findall(r'(?<!\w)#([\wÀ-ÿ-]{2,35})\b', source):
        key = tag.casefold()
        if key in seen or key in {'short', 'shorts', 'lachainedubricolage'}:
            continue
        seen.add(key)
        found.append('#' + tag)
        if len(found) >= limit:
            break
    return found


# Questions de recherche ciblées, vérifiées contre les descriptions de ces
# vidéos. Une question qui n'est pas documentée ne doit pas être ajoutée.
SEARCH_QUESTIONS = {
    '-rfWTS3UIzE': (
        ("Comment refaire la plomberie d'une maison en multicouche ?",
         "Ce tutoriel présente la conception du réseau sanitaire domestique, depuis l'arrivée d'eau jusqu'à la distribution vers les points de puisage."),
        ("Comment organiser une installation d'eau chaude et d'eau froide avec des nourrices ?",
         "La vidéo aborde l'alimentation du chauffe-eau et des nourrices, les départs vers les équipements et le choix des diamètres de tubes."),
        ("Où prévoir une vanne d'arrêt et un réducteur de pression ?",
         "La présentation parle de la vanne d'arrêt principale et du réducteur de pression lorsque la pression du réseau est trop élevée."),
    ),
    'X62wo2YUgIA': (
        ("Comment réaliser un sertissage sur du multicouche ?",
         "Cette vidéo montre une partie consacrée au sertissage multicouche, à partir de 08:59 selon le sommaire publié par l'auteur."),
        ("Peut-on voir du sertissage sur cuivre et multicouche ?",
         "Le sommaire de cette vidéo présente d'abord le sertissage cuivre, puis le sertissage multicouche et les sertisseuses."),
    ),
    'nGJORtAWj3Y': (
        ("Quels éléments trouve-t-on dans une installation de plomberie domestique ?",
         "Cette présentation traite des tuyaux, des raccords, des gaines, des fixations, des diamètres, des équipements et de l'évacuation PVC."),
    ),
    'aFZbJm7qbw8': (
        ("Comment coller un tuyau PVC d'évacuation ?",
         "Le tutoriel couvre la préparation, la coupe, l'ébavurage, le nettoyage, le choix de la colle et l'assemblage des raccords PVC."),
    ),
    'v-Xh6-B4Phk': (
        ("Pourquoi mon chauffe-eau électrique ne chauffe plus ?",
         "La vidéo présente des contrôles de l'alimentation, du contacteur heures creuses, du thermostat et de la résistance."),
    ),
}

def search_questions(video: dict) -> list[tuple[str, str]]:
    """Questions documentées seulement pour les vidéos contrôlées."""
    questions = list(SEARCH_QUESTIONS.get(video.get('id', ''), ()))
    enriched = enriched_content(video)
    if enriched:
        known = {q for q, _ in questions}
        questions += [(q, a) for q, a in enriched['faq'] if q not in known]
    return questions


# V7 — adresses avec mots-clés, contenus enrichis et maillage chauffage.
# Aucun conseil technique nouveau : les textes ci-dessous reprennent les
# fiches éditoriales préparées et vérifiées pour la purge, la pression de
# chaudière et le boudin de porte. Diagnostic purge : froid en haut / chaud
# en bas = air piégé ; chaud en haut / froid en bas = embouage.

def _plain(text: str) -> str:
    text = unicodedata.normalize('NFKD', str(text or ''))
    return ''.join(c for c in text if not unicodedata.combining(c)).lower()


def slugify_title(title: str) -> str:
    """Adresse lisible dérivée du titre public : sans accents ni hashtags."""
    text = re.sub(r'(?<!\w)#[\w-]+', '', str(title or ''))
    text = _plain(text).replace('&', ' et ')
    slug = '-'.join(re.findall(r'[a-z0-9]+', text))
    if len(slug) > 72:
        slug = slug[:72].rsplit('-', 1)[0]
    return slug.strip('-') or 'video-bricolage'


def video_slug(video: dict) -> str:
    enriched = enriched_content(video)
    if enriched and enriched.get('slug'):
        return enriched['slug']
    return slugify_title(seo_title(video))


def assign_slugs(videos: list[dict], registry: dict | None = None) -> dict[str, str]:
    """Attribue une adresse stable à chaque vidéo.

    Le registre (data/slugs.json, commité par le robot de publication) fige
    l'adresse dès la première publication : un titre YouTube modifié ensuite
    ne change plus l'URL. Les nouvelles vidéos reçoivent un slug dérivé de
    leur titre, dans l'ordre de publication, avec suffixe -2, -3… en cas de
    collision. Un slug ne peut pas être égal à l'identifiant YouTube d'une
    autre vidéo (il entrerait en conflit avec sa page de redirection).
    """
    registry = registry or {}
    ids = {v.get('id') for v in videos}
    assigned: dict[str, str] = {}
    used: set[str] = set()
    for video in videos:
        slug = str(registry.get(video.get('id'), '')).strip()
        if (re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', slug)
                and slug not in used and slug not in ids):
            assigned[video['id']] = slug
            used.add(slug)
    pending = [v for v in videos if v.get('id') not in assigned]
    pending.sort(key=lambda v: (v.get('published') or '', v.get('id') or ''))
    for video in pending:
        base = video_slug(video)
        slug, suffix = base, 2
        while slug in used or slug in ids:
            slug = f'{base}-{suffix}'
            suffix += 1
        assigned[video['id']] = slug
        used.add(slug)
    return assigned


# Contenus enrichis : activés par mots-clés du titre, dès que la vidéo est
# synchronisée depuis YouTube. Textes repris des fiches éditoriales vérifiées.
ENRICHED_CONTENT = (
    {
        'key': 'purge',
        'match': ('froid en haut', 'purge'),
        'slug': 'radiateur-froid-en-haut-purge',
        'meta': "Radiateur froid en haut et chaud en bas ? C'est de l'air piégé. Voici comment purger un radiateur en 2 minutes avec une clé de purge, étape par étape.",
        'answer': "Si ton radiateur est froid en haut et chaud en bas, de l'air est piégé dans sa partie haute et empêche l'eau chaude de monter. La solution est de le purger : 2 minutes, une clé de purge et un chiffon suffisent.",
        'steps': (
            "Baisser ou couper le chauffage.",
            "Placer la clé de purge sur le purgeur, en haut du radiateur, avec un chiffon dessous.",
            "Ouvrir doucement : l'air sort d'abord, puis l'eau coule en filet — refermer à ce moment-là.",
            "Vérifier la pression de la chaudière, remettre en route et contrôler que le haut du radiateur chauffe.",
        ),
        'faq': (
            ("Et si c'est le bas du radiateur qui reste froid ?",
             "Ce n'est pas de l'air mais des boues accumulées dans le fond : c'est l'embouage. Voir la vidéo « Radiateur chaud en haut et froid en bas ? Attention à l'embouage ! »"),
            ("La pression a baissé après la purge, c'est normal ?",
             "Oui, un peu d'eau est sortie. Remets la pression entre 1 et 1,5 bar à froid — voir la vidéo pression de chaudière."),
        ),
        'links': ('embouage', 'pression'),
    },
    {
        'key': 'pression',
        'match': ('pression', 'chaudiere'),
        'slug': 'pression-chaudiere-trop-basse',
        'meta': "Chaudière sous 1 bar ? Voici comment remettre la pression entre 1 et 1,5 bar en 2 minutes avec le robinet de remplissage, avant d'appeler un chauffagiste.",
        'answer': "À froid, la pression d'une chaudière doit être entre 1 et 1,5 bar. En dessous de 1 bar, elle peut se mettre en sécurité et ne plus chauffer. Le robinet de remplissage, sous la chaudière, permet de remettre la pression soi-même en 2 minutes.",
        'steps': (
            "Regarder le manomètre : si l'aiguille est sous 1 bar à froid, la pression est trop basse.",
            "Repérer le robinet de remplissage sous la chaudière.",
            "Ouvrir doucement en regardant l'aiguille monter.",
            "S'arrêter entre 1 et 1,5 bar, bien refermer le robinet, la chaudière peut repartir.",
        ),
        'faq': (
            ("Quelle pression ne faut-il pas dépasser ?",
             "Ne pas dépasser 2 bar à froid."),
            ("La pression retombe vite après le remplissage ?",
             "Si elle redescend rapidement, il y a probablement une fuite ou un vase d'expansion fatigué : c'est le chauffagiste."),
            ("La pression a baissé après une purge de radiateur ?",
             "C'est normal, un peu d'eau est sortie pendant la purge. Voir la vidéo purge radiateur."),
        ),
        'links': ('purge',),
    },
    {
        'key': 'boudin',
        'match': ('boudin',),
        'slug': 'courant-air-sous-porte-boudin',
        'meta': "Tu sens le froid passer sous ta porte ? Un boudin double isolant à environ 5 € s'installe en 2 minutes, sans visser, et bloque le courant d'air.",
        'answer': "Le froid qui passe sous une porte vient du jour entre le bas de la porte et le sol. Un boudin double isolant, glissé sous la porte, bloque ce courant d'air en 2 minutes, sans outil et sans visser.",
        'steps': (
            "Repérer le jour sous la porte, là où l'air froid passe.",
            "Glisser le boudin double dessous, un côté dedans, un côté dehors.",
            "Ouvrir et fermer la porte : le boudin suit le mouvement, rien à visser.",
            "Vérifier à la main : plus d'air froid qui passe.",
        ),
        'faq': (
            ("Combien coûte un boudin double ?",
             "Environ 5 € en magasin de bricolage."),
            ("Faut-il le fixer ?",
             "Non, il tient sous la porte et suit son ouverture."),
        ),
        'links': ('purge', 'pression', 'embouage'),
    },
)


def enriched_content(video: dict) -> dict | None:
    title = _plain(video.get('title') or '')
    for item in ENRICHED_CONTENT:
        if all(word in title for word in item['match']):
            return item
    return None


# Maillage « chauffage / ne plus avoir froid » : pages qui se répondent.
CLUSTER_KEYS = {
    'chauffe-mal': ('radiateur', 'chauffe mal'),
    'embouage': ('embouage',),
    'purge': ('froid en haut', 'purge'),
    'pression': ('pression', 'chaudiere'),
    'boudin': ('boudin',),
}
CLUSTER_ORDER = ('chauffe-mal', 'embouage', 'purge', 'pression', 'boudin')


def cluster_key(video: dict) -> str | None:
    title = _plain(video.get('title') or '')
    for key in CLUSTER_ORDER:
        if all(word in title for word in CLUSTER_KEYS[key]):
            return key
    return None


def cluster_videos(video: dict, catalog: list[dict]) -> list[dict]:
    """Autres vidéos du dossier chauffage présentes au catalogue."""
    own = cluster_key(video)
    if not own:
        return []
    by_key = {}
    for candidate in catalog:
        key = cluster_key(candidate)
        if key and key != own and key not in by_key:
            by_key[key] = candidate
    return [by_key[key] for key in CLUSTER_ORDER if key in by_key]
