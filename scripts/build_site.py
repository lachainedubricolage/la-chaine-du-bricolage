#!/usr/bin/env python3
"""Site statique YouTube pour La chaîne du bricolage. Bibliothèque standard uniquement.

Synchronisation : flux public YouTube (15 entrées récentes), avec import complet
optionnel par YouTube Data API v3 si YOUTUBE_API_KEY est défini.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from seo_content import TOPICS, topic_slug, seo_title, seo_summary, documented_points, chapters, video_reference, related_videos, video_hashtags, search_questions, assign_slugs, enriched_content, cluster_videos

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / 'site'
ARCHIVE = ROOT / 'data' / 'catalogue.json'
CHANNEL_ID = 'UCyatFL7-rszo54ExBQ7lhRg'
CHANNEL_URL = 'https://www.youtube.com/@Lachainedubricolage'
INSTAGRAM_URL = 'https://www.instagram.com/lachainedubricolage/'
FACEBOOK_URL = 'https://www.facebook.com/profile.php?id=61595827054961'
FEED_URL = f'https://www.youtube.com/feeds/videos.xml?channel_id={CHANNEL_ID}'
CHANNEL_NAME = 'La chaîne du bricolage'
CONTACT_EMAIL = 'Contact.lachainedubricolage@gmail.com'
USER_AGENT = 'LaChaineDuBricolageWebsite/1.0 (public YouTube metadata; GitHub Actions)'


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT, 'Accept': 'application/xml,application/json,*/*'})
    last_error = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=18) as r:
                return r.read()
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(1 + attempt)
    safe_endpoint = urllib.parse.urlparse(url)
    raise RuntimeError(f'Échec de récupération : {safe_endpoint.scheme}://{safe_endpoint.netloc}{safe_endpoint.path} : {last_error}')


def shorten(text: str, n=185) -> str:
    text = re.sub(r'\s+', ' ', text or '').strip()
    return text if len(text) <= n else text[:n - 1].rsplit(' ', 1)[0] + '…'


def category(title: str, description: str = '') -> str:
    text = (title + ' ' + description[:180]).lower()
    # Donner la priorité aux tutoriels techniques, puis aux essais d'outillage.
    categories = [
        ('Chauffage', ('radiateur', 'purge', 'chauffage', 'chauffe-eau', 'chauffe eau', 'pompe à chaleur', 'thermostat', 'circulateur', 'chaudière')),
        ('Plomberie', ('plomberie', 'multicouche', 'sertir', 'raccord', 'robinet', 'évacuation', 'pvc', 'nourrice', 'tuyau', 'siphon')),
        ('Électricité', ('électricit', 'tableau électrique', 'prise électrique', 'disjoncteur', 'interrupteur', 'luminaire')),
        ('Rénovation', ('rénovation', 'peinture', 'enduit', 'carrelage', 'isolation', 'placo', 'porte de garage', 'menuiserie', 'maçonnerie')),
        ('Tests & outillage', ('parkside', 'visseuse', 'perceuse', 'aspirateur', 'déballage', 'test ', 'essai', 'avis ', 'outil', 'meuleuse', 'ponceuse', 'scie')),
    ]
    for label, terms in categories:
        if any(term in text for term in terms):
            return label
    return 'Conseils & astuces'


def classify_short(title: str, description: str = '', duration_seconds=None) -> bool:
    if re.search(r'(?i)(?:#shorts?\b|\bshorts?\b)', title + ' ' + description[:250]):
        return True
    # Depuis octobre 2024, YouTube autorise les Shorts jusqu'à 3 minutes.
    # Il ne s'agit PAS d'un indicateur officiel du format Short.
    return duration_seconds is not None and duration_seconds <= 180


def normalize(item: dict) -> dict | None:
    vid = str(item.get('id', '')).strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{11}', vid):
        return None
    title = str(item.get('title') or 'Vidéo de bricolage').strip()
    description = str(item.get('description') or '').strip()
    published = str(item.get('published') or '')
    duration = item.get('duration_seconds')
    if duration is not None:
        try: duration = int(duration)
        except (TypeError, ValueError): duration = None
    result = {
        'id': vid,
        'title': title[:350],
        'description': description[:12000],
        'published': published,
        'url': f'https://www.youtube.com/watch?v={vid}',
        'thumbnail': f'https://i.ytimg.com/vi/{vid}/hqdefault.jpg',
        'category': category(title, description),
        'short': classify_short(title, description, duration),
        'duration_seconds': duration,
    }
    return result



def resolve_channel_id() -> str:
    """Obtient l'identifiant public depuis l'URL officielle @Lachainedubricolage.

    Ne pas faire confiance à l'ID stocké si YouTube a renvoyé un autre canal.
    En cas d'échec de résolution, la validation stricte du flux reste active.
    """
    try:
        page = fetch(CHANNEL_URL).decode('utf-8', errors='replace')
        patterns = (
            r'"externalId"\s*:\s*"(UC[A-Za-z0-9_-]{22})"',
            r'"channelId"\s*:\s*"(UC[A-Za-z0-9_-]{22})"',
            r'"browseId"\s*:\s*"(UC[A-Za-z0-9_-]{22})"',
            r'channel_id=(UC[A-Za-z0-9_-]{22})',
            r'/channel/(UC[A-Za-z0-9_-]{22})',
        )
        for pattern in patterns:
            match = re.search(pattern, page)
            if match:
                return match.group(1)
        print('Impossible de lire l’identifiant sur la page de la chaîne ; vérification RSS stricte conservée.', file=sys.stderr)
    except Exception as exc:
        print(f'Page YouTube de la chaîne temporairement indisponible : {exc}', file=sys.stderr)
    return CHANNEL_ID


def fetch_rss() -> list[dict]:
    xml = ET.fromstring(fetch(FEED_URL))
    ns = {'atom': 'http://www.w3.org/2005/Atom', 'yt': 'http://www.youtube.com/xml/schemas/2015', 'media': 'http://search.yahoo.com/mrss/'}
    result = []
    channel_id_in_feed = xml.findtext('yt:channelId', default='', namespaces=ns)
    if channel_id_in_feed and channel_id_in_feed not in (CHANNEL_ID, CHANNEL_ID[2:]):
        raise RuntimeError(f'Le flux YouTube ne correspond pas à la chaîne attendue : attendu={CHANNEL_ID}, reçu={channel_id_in_feed}. Vérifier la page @Lachainedubricolage.')
    for entry in xml.findall('atom:entry', ns):
        video_id = entry.findtext('yt:videoId', default='', namespaces=ns)
        media_group = entry.find('media:group', ns)
        description = ''
        if media_group is not None:
            description = media_group.findtext('media:description', default='', namespaces=ns)
        data = normalize({'id': video_id, 'title': entry.findtext('atom:title', default='', namespaces=ns), 'description': description, 'published': entry.findtext('atom:published', default='', namespaces=ns)})
        if data: result.append(data)
    return result


def api_json(endpoint: str, params: dict) -> dict:
    url = 'https://www.googleapis.com/youtube/v3/' + endpoint + '?' + urllib.parse.urlencode(params)
    return json.loads(fetch(url))


def iso_duration_seconds(value: str) -> int | None:
    m = re.fullmatch(r'P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?', value or '')
    if not m: return None
    d, h, minute, s = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + minute * 60 + s


def fetch_complete_catalog(key: str) -> list[dict]:
    """Importe les vidéos publiques avec l'API officielle; clé facultative."""
    channels = api_json('channels', {'part': 'contentDetails', 'id': CHANNEL_ID, 'key': key})
    items = channels.get('items', [])
    if not items: raise RuntimeError('Chaîne YouTube introuvable dans l’API.')
    playlist = items[0]['contentDetails']['relatedPlaylists']['uploads']
    ids = []
    page = None
    for _ in range(200):  # garde-fou : 10 000 vidéos maximum
        params = {'part': 'contentDetails', 'playlistId': playlist, 'maxResults': 50, 'key': key}
        if page: params['pageToken'] = page
        data = api_json('playlistItems', params)
        ids.extend(x['contentDetails']['videoId'] for x in data.get('items', []) if x.get('contentDetails', {}).get('videoId'))
        page = data.get('nextPageToken')
        if not page: break
    videos = []
    for i in range(0, len(ids), 50):
        data = api_json('videos', {'part': 'snippet,contentDetails,status', 'id': ','.join(ids[i:i + 50]), 'key': key})
        for entry in data.get('items', []):
            snippet = entry.get('snippet', {})
            if entry.get('status', {}).get('privacyStatus') not in (None, 'public'):
                continue
            videos.append(normalize({
                'id': entry['id'], 'title': snippet.get('title'), 'description': snippet.get('description'),
                'published': snippet.get('publishedAt'),
                'duration_seconds': iso_duration_seconds(entry.get('contentDetails', {}).get('duration', '')),
            }))
    return [x for x in videos if x is not None]


def merge(existing: list[dict], incoming: list[dict]) -> list[dict]:
    # Les nouvelles métadonnées remplacent les précédentes sans effacer les champs connus
    by_id = {x['id']: x for x in existing if isinstance(x, dict) and x.get('id')}
    for item in incoming:
        if item['id'] in by_id:
            previous = by_id[item['id']]
            if item.get('duration_seconds') is None and previous.get('duration_seconds') is not None:
                item['duration_seconds'] = previous['duration_seconds']
                item['short'] = classify_short(item['title'], item['description'], item['duration_seconds'])
            if not item.get('description') and previous.get('description'):
                item['description'] = previous['description']
            if not item.get('published') and previous.get('published'):
                item['published'] = previous['published']
        by_id[item['id']] = item
    return sorted(by_id.values(), key=lambda x: x.get('published') or '', reverse=True)


def escape(v) -> str:
    return html.escape(str(v or ''), quote=True)


def path_url(base_path: str, path: str) -> str:
    return base_path + path.lstrip('/')


def video_path(video: dict, slugs: dict | None = None) -> str:
    slug = (slugs or {}).get(video['id']) or assign_slugs([video])[video['id']]
    return 'videos/' + slug + '/'


def redirect_page(target_path: str, absolute_target: str, title: str) -> str:
    """Redirection permanente côté navigateur depuis l'ancienne adresse.

    GitHub Pages ne permet pas de vraie redirection 301 : page minimale avec
    canonical vers la nouvelle adresse, noindex et rafraîchissement immédiat.
    """
    canonical = f'<link rel="canonical" href="{escape(absolute_target)}">' if absolute_target else ''
    # Même suivi Cloudflare que les autres pages : le workflow vérifie sa
    # présence dans chaque index.html généré, redirections comprises.
    analytics_token = os.environ.get('CF_WEB_ANALYTICS_TOKEN', '').strip()
    analytics_tag = (
        '<script defer src="https://static.cloudflareinsights.com/beacon.min.js" '
        + "data-cf-beacon='{" + '"token":"' + analytics_token + '"}' + "'></script>"
        if re.fullmatch(r'[0-9a-fA-F]{32}', analytics_token) else ''
    )
    return f'''<!doctype html><html lang="fr"><head><meta charset="utf-8">{analytics_tag}
<title>{escape(title)} | La chaîne du bricolage</title>
<meta name="robots" content="noindex, follow">{canonical}
<meta http-equiv="refresh" content="0; url={escape(target_path)}">
<script>location.replace({json.dumps(target_path)});</script></head>
<body><p>Cette vidéo a une nouvelle adresse :
<a href="{escape(target_path)}">{escape(title)}</a>.</p></body></html>'''


def date_fr(iso: str) -> str:
    try:
        value = dt.datetime.fromisoformat(iso.replace('Z', '+00:00'))
        return value.strftime('%d/%m/%Y')
    except (ValueError, TypeError): return ''


def card(v: dict, base_path: str, slugs: dict | None = None) -> str:
    href = path_url(base_path, video_path(v, slugs))
    public_title = seo_title(v)
    summary = seo_summary(v)
    dur = v.get('duration_seconds')
    duration = f'{dur // 60}:{dur % 60:02d}' if dur is not None else ''
    return f'''<article class="video-card" data-cat="{escape(topic_slug(v['category']))}">
<a href="{escape(href)}" class="thumb-link" aria-label="Voir {escape(public_title)}">
<img src="{escape(v['thumbnail'])}" alt="Miniature : {escape(public_title)}" loading="lazy" width="480" height="270">
<span class="card-badge" data-cat="{escape(topic_slug(v['category']))}">{escape(v['category'])}{' · Short' if v['short'] else ''}</span><span class="thumb-play" aria-hidden="true">▶</span>{'<span class="duration">' + duration + '</span>' if duration else ''}
</a><div class="card-content"><h3><a href="{escape(href)}">{escape(public_title)}</a></h3>
<span class="eyebrow">La chaîne du bricolage · {escape(v['category'])}{' · Short' if v['short'] else ''}</span>
<p>{escape(shorten(summary, 88))}</p>
<div class="card-footer"><span>{escape(date_fr(v['published']))}</span><a href="{escape(href)}" aria-label="Découvrir {escape(public_title)}">Voir la vidéo ↗</a></div></div></article>'''

def logo(base_path: str) -> str:
    avatar = path_url(base_path, 'assets/chaine-logo.jpg')
    return f'''<a class="brand" href="{escape(base_path)}" aria-label="La chaîne du bricolage : accueil"><span class="brand-icon"><img src="{escape(avatar)}" alt="" width="53" height="53"></span><span class="brand-copy"><strong>LA CHAÎNE DU <em>BRICOLAGE</em></strong><small>TUTOS · ASTUCES · OUTILLAGE</small></span></a>'''

def layout(title: str, description: str, content: str, base_path: str, full_url: str = '', image: str = '', schema: str = '', extra_head: str = '', og_type: str = 'website') -> str:
    canonical = f'<link rel="canonical" href="{escape(full_url)}">' if full_url else ''
    ogurl = f'<meta property="og:url" content="{escape(full_url)}">' if full_url else ''
    if not image and full_url:
        image = urllib.parse.urljoin(full_url, base_path + 'assets/chaine-banniere-couleurs.jpg')
    ogimage = f'<meta property="og:image" content="{escape(image)}"><meta property="og:image:alt" content="{escape(title)}">' if image else ''
    twitter_image = f'<meta name="twitter:image" content="{escape(image)}"><meta name="twitter:image:alt" content="{escape(title)}">' if image else ''
    safe_schema = schema.replace('&', r'\u0026').replace('<', r'\u003c').replace('>', r'\u003e')
    schema_tag = f'<script type="application/ld+json">{safe_schema}</script>' if schema else ''
    css = path_url(base_path, 'assets/style.css')
    script = path_url(base_path, 'assets/app.js')
    search_url = path_url(base_path, 'catalogue/')
    analytics_token = os.environ.get('CF_WEB_ANALYTICS_TOKEN', '').strip()
    analytics_tag = (
        '<script defer src="https://static.cloudflareinsights.com/beacon.min.js" '
        + "data-cf-beacon='{" + '"token":"' + analytics_token + '"}' + "'></script>"
        if re.fullmatch(r'[0-9a-fA-F]{32}', analytics_token) else ''
    )
    return f'''<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="theme-color" content="#0b3d91"><meta name="color-scheme" content="light"><title>{escape(title)}</title><meta name="description" content="{escape(description)}">
{canonical}<meta property="og:type" content="{escape(og_type)}"><meta property="og:locale" content="fr_FR"><meta property="og:site_name" content="La chaîne du bricolage"><meta property="og:title" content="{escape(title)}"><meta property="og:description" content="{escape(description)}">{ogurl}{ogimage}<meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="{escape(title)}"><meta name="twitter:description" content="{escape(description)}">{twitter_image}
<meta name="robots" content="index, follow, max-image-preview:large, max-video-preview:-1"><link rel="preconnect" href="https://i.ytimg.com"><link rel="preconnect" href="https://www.youtube-nocookie.com"><link rel="alternate" type="application/atom+xml" title="Nouvelles vidéos" href="{escape(path_url(base_path, 'feed.xml'))}"><link rel="icon" href="{escape(path_url(base_path, 'assets/chaine-logo.jpg'))}" type="image/jpeg"><link rel="stylesheet" href="{escape(css)}">{schema_tag}{extra_head}</head>
<body data-base="{escape(base_path)}"><a class="skip" href="#contenu">Aller au contenu</a>
<header class="site-header"><div class="container nav-shell">{logo(base_path)}
<form class="header-search" role="search" action="{escape(search_url)}" method="get"><input type="search" name="q" aria-label="Rechercher un tutoriel" placeholder="Rechercher un tuto, un outil…"><button type="submit" aria-label="Lancer la recherche">⌕</button></form>
<nav class="nav-links" aria-label="Navigation principale"><a href="{escape(base_path)}">Accueil</a><a href="{escape(search_url)}">Vidéos</a><a href="{escape(path_url(base_path, 'catalogue/?format=court'))}">Shorts</a><a href="{escape(path_url(base_path, 'a-propos/'))}">À propos</a></nav>
<a class="nav-cta" href="{CHANNEL_URL}" target="_blank" rel="noopener noreferrer"><span class="yt-mark" aria-hidden="true">▶</span>S’abonner</a>
<button class="mobile-menu" type="button" aria-label="Ouvrir le menu" aria-expanded="false">☰</button></div>
<nav class="mobile-nav" aria-label="Menu mobile" hidden><a href="{escape(base_path)}">Accueil</a><a href="{escape(search_url)}">Toutes les vidéos</a><a href="{escape(path_url(base_path, 'a-propos/'))}">À propos</a><a href="{escape(path_url(base_path, 'catalogue/?categorie=Tests%20%26%20outillage'))}">Tests d’outils</a><a href="{escape(path_url(base_path, 'catalogue/?format=court'))}">Shorts</a></nav></header>
<main id="contenu">{content}</main>
<footer class="footer"><div class="container footer-main"><div>{logo(base_path)}<p>La chaîne d’un bricoleur pour les bricoleurs. Des vidéos pratiques pour apprendre, progresser et réussir ses travaux.</p></div>
<div><span class="footer-label">EXPLORER</span><a href="{escape(search_url)}">Vidéos & tutoriels</a><a href="{escape(path_url(base_path, 'a-propos/'))}">À propos de la chaîne</a><a href="{escape(path_url(base_path, 'catalogue/?format=court'))}">Shorts</a><a href="{CHANNEL_URL}" target="_blank" rel="noopener noreferrer">Chaîne YouTube</a><a href="{escape(path_url(base_path, 'feed.xml'))}">Flux des publications</a></div>
<div><span class="footer-label">SUIVRE LA CHAÎNE</span><div class="social-links"><a href="{CHANNEL_URL}" target="_blank" rel="noopener noreferrer">YouTube</a><a href="{INSTAGRAM_URL}" target="_blank" rel="noopener noreferrer">Instagram</a><a href="{FACEBOOK_URL}" target="_blank" rel="noopener noreferrer">Facebook</a></div></div>
<div><span class="footer-label">NOUS CONTACTER</span><a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a><p>Les démonstrations ne remplacent pas les consignes de sécurité, les notices fabricants ni l’intervention d’un professionnel lorsque nécessaire.</p></div></div>
<div class="container footer-bottom"><span>© {dt.datetime.now().year} La chaîne du bricolage</span><span>Site indépendant, vidéos diffusées via YouTube</span></div></footer>
<script src="{escape(script)}" defer></script>{analytics_tag}</body></html>'''

def render_grid(videos: list[dict], base_path: str, slugs: dict | None = None) -> str:
    if videos: return '<div class="video-grid" id="video-grid">' + ''.join(card(v, base_path, slugs) for v in videos) + '</div>'
    return '''<div class="empty-state" id="video-grid"><div class="empty-icon">↻</div><h3>Les vidéos arrivent ici automatiquement</h3><p>Le catalogue sera renseigné dès la première synchronisation YouTube après publication du site.</p><a href="https://www.youtube.com/@Lachainedubricolage" target="_blank" rel="noopener noreferrer">Accéder à la chaîne YouTube ↗</a></div>'''


def filters() -> str:
    return '''<div class="filters" id="filters"><div class="search-wrap"><span aria-hidden="true">⌕</span><input id="search" type="search" placeholder="Une question, un outil, un matériau…" aria-label="Rechercher une vidéo" autocomplete="off"></div><div class="filter-row"><select id="category" aria-label="Filtrer par sujet"><option value="">Tous les sujets</option><option>Chauffage</option><option>Plomberie</option><option>Électricité</option><option>Rénovation</option><option>Tests &amp; outillage</option><option>Conseils &amp; astuces</option></select><select id="format" aria-label="Filtrer par durée"><option value="">Tous les formats</option><option value="court">Formats courts</option><option value="long">Vidéos longues / autres</option></select><span id="result-count" aria-live="polite"></span></div></div>'''


def homepage(videos: list[dict], base_path: str, site_url: str, slugs: dict | None = None) -> str:
    slugs = slugs if slugs is not None else assign_slugs(videos)
    latest = videos[0] if videos else None
    logo_src = escape(path_url(base_path, 'assets/chaine-logo.jpg'))
    banner_src = escape(path_url(base_path, 'assets/chaine-banniere-couleurs.jpg'))
    featured = f'''<div class="hero-video"><a href="{escape(path_url(base_path, video_path(latest, slugs)))}"><img src="{escape(latest['thumbnail'])}" alt="{escape(latest['title'])}" width="640" height="360"><span class="featured-play" aria-hidden="true">▶</span></a><div class="feature-caption"><small>DERNIÈRE VIDÉO PUBLIÉE</small><strong>{escape(latest['title'])}</strong></div></div>''' if latest else f'''<div class="hero-video hero-placeholder"><div class="placeholder-visual"><img src="{logo_src}" alt="" width="80" height="80"><span>TUTOS · ASTUCES · OUTILLAGE</span></div><div class="feature-caption"><small>NOUVELLES PUBLICATIONS</small><strong>Les dernières vidéos apparaîtront ici automatiquement</strong></div></div>'''
    header = f'''<div class="channel-wrap"><div class="container"><div class="channel-banner"><img src="{banner_src}" alt="Bannière officielle de La chaîne du bricolage, bleue et orange" width="1776" height="616"></div><div class="channel-profile"><img class="profile-avatar" src="{logo_src}" alt="Logo officiel de La chaîne du bricolage" width="102" height="102"><div class="profile-info"><h1>La chaîne du bricolage</h1><p class="profile-handle">@Lachainedubricolage · Tutoriels & tests d’outillage</p><p class="profile-bio">La chaîne d’un bricoleur pour les bricoleurs. Apprenez les bons gestes et réalisez vos projets vous-même.</p></div><a class="subscribe-btn" href="{CHANNEL_URL}" target="_blank" rel="noopener noreferrer">▶ &nbsp;S’abonner sur YouTube</a></div><nav class="channel-tabs" aria-label="Rubriques de la chaîne"><a href="{escape(base_path)}" aria-current="page">Accueil</a><a href="{escape(path_url(base_path, 'catalogue/'))}">Vidéos</a><a href="{escape(path_url(base_path, 'catalogue/?format=court'))}">Shorts</a><a href="{escape(path_url(base_path, 'catalogue/?categorie=Tests%20%26%20outillage'))}">Tests d’outillage</a><a href="{escape(path_url(base_path, 'catalogue/?categorie=Plomberie'))}">Plomberie</a><a href="{escape(path_url(base_path, 'catalogue/?categorie=Chauffage'))}">Chauffage</a></nav></div></div>'''
    welcome = f'''<section class="home-main"><div class="container"><div class="welcome-strip"><div class="welcome-copy"><span class="label-row">BIENVENUE SUR LA CHAÎNE</span><h2>Le bricolage,<br><em>à la portée de tous.</em></h2><p>Plomberie, chauffage, rénovation et outillage : des démonstrations claires, des astuces utiles et des tests concrets pour avancer dans vos projets.</p><div class="welcome-actions"><a class="btn btn-primary" href="{escape(path_url(base_path, 'catalogue/'))}">Découvrir les tutoriels →</a><a class="btn btn-outline" href="{CHANNEL_URL}" target="_blank" rel="noopener noreferrer">Voir sur YouTube ▶</a></div></div>{featured}</div></div></section>'''
    themes=[('Chauffage','♨','Chauffage'),('Plomberie','⌁','Plomberie'),('Tests & outillage','⚒','Tests & outillage'),('Rénovation','▱','Rénovation'),('Électricité','ϟ','Électricité')]
    theme_cards=''.join(f'<a class="theme-card" data-cat="{escape(topic_slug(c))}" href="{escape(path_url(base_path, "sujets/" + topic_slug(c) + "/"))}"><span class="theme-glyph" aria-hidden="true">{icon}</span><strong>{escape(label)}</strong></a>' for label, icon,c in themes)
    heating = []
    seen_cluster = set()
    for v in videos:
        for linked in cluster_videos(v, videos):
            if linked['id'] not in seen_cluster:
                seen_cluster.add(linked['id'])
                heating.append(linked)
    heating_section = ''
    if len(heating) >= 2:
        heating_links = ''.join(
            '<li><a href="' + escape(path_url(base_path, video_path(v, slugs))) + '">' + escape(seo_title(v)) + '</a></li>'
            for v in heating[:5])
        heating_section = ('<section class="section-top"><div class="container"><div class="section-heading"><div>'
            '<span class="overline">GUIDES CHAUFFAGE</span><h2>Radiateur froid, chaudière en panne : <em>les réponses</em></h2></div>'
            '<p>Les problèmes de chauffage les plus recherchés en hiver, expliqués en vidéo.</p></div>'
            '<ul class="guide-feature">' + heating_links + '</ul></div></section>')
    sections=f'''<section class="section-top"><div class="container"><div class="section-heading"><div><span class="overline">RETROUVEZ VOS SUJETS</span><h2>Qu’est-ce qu’on bricole aujourd’hui ?</h2></div><p>Un sujet, un bon geste, le bon tuto. Explorez la chaîne selon vos besoins.</p></div><div class="theme-grid">{theme_cards}</div>{'<p class="guide-feature"><a href="' + escape(path_url(base_path, 'guides/plomberie-multicouche/')) + '">Commencer la plomberie de sa maison : guide vidéo multicouche ↗</a></p>' if any(v['id'] == '-rfWTS3UIzE' for v in videos) else ''}</div></section>
<section class="listing-section"><div class="container"><div class="section-heading"><div><span class="overline">LES NOUVEAUTÉS DE LA CHAÎNE</span><h2>Dernières vidéos & Shorts</h2></div><a class="text-link" href="{escape(path_url(base_path, 'catalogue/'))}">Voir toutes les vidéos →</a></div>{render_grid(videos[:9],base_path,slugs)}<div class="center-action"><a class="btn btn-dark" href="{escape(path_url(base_path, 'catalogue/'))}">Explorer toutes les vidéos →</a></div></div></section>
{heating_section}<section class="mission"><div class="container mission-inner"><div class="mission-graphic" aria-hidden="true"><span>APPRENDRE.</span><span>BRICOLER.</span><span>RÉUSSIR.</span></div><div class="mission-copy"><span class="overline">LA PHILOSOPHIE DE LA CHAÎNE</span><h2>Du concret, pour <em>bricoler soi-même.</em></h2><p>Débutant ou passionné, retrouvez des tutos, des essais d’outillage à main et électroportatif, et des explications utiles sans discours promotionnel inutile.</p><a class="btn btn-primary" href="{CHANNEL_URL}" target="_blank" rel="noopener noreferrer">Rejoindre la chaîne YouTube →</a><p><a href="{escape(path_url(base_path, 'a-propos/'))}">Découvrir la chaîne et sa démarche ↗</a></p></div></div></section>
<section class="newsletter-like"><div class="container closing"><span class="overline">À RETROUVER ICI</span><h2>Une nouvelle vidéo publiée ? <em>Elle arrive ici.</em></h2><p>Le site récupère automatiquement les nouvelles publications YouTube après la mise en ligne et l’activation de la synchronisation.</p><a class="btn btn-dark" href="{escape(path_url(base_path, 'catalogue/'))}">Voir la vidéothèque →</a></div></section>'''
    root = site_url or CHANNEL_URL
    graph = [
        {'@type':'WebSite','@id':root+'#website','name':CHANNEL_NAME,
         'alternateName':['La Chaine du Bricolage','La chaîne du bricolage YouTube'],
         'url':root,'inLanguage':'fr-FR',
         'description':'Site officiel de La chaîne du bricolage : tutoriels vidéo gratuits et tests d’outillage.',
         'publisher':{'@id':root+'#publisher'}},
        {'@type':'Organization','@id':root+'#publisher','name':CHANNEL_NAME,
         'url':root,'sameAs':[CHANNEL_URL,INSTAGRAM_URL,FACEBOOK_URL],
         'logo':(site_url.rstrip('/')+'/assets/chaine-logo.jpg' if site_url else CHANNEL_URL)},
        {'@type':'WebPage','@id':root+'#webpage','url':root,
         'name':'La chaîne du bricolage – Site officiel',
         'isPartOf':{'@id':root+'#website'},
         'about':{'@id':root+'#publisher'},'inLanguage':'fr-FR'}
    ]
    schema=json.dumps({'@context':'https://schema.org','@graph':graph},ensure_ascii=False)
    return layout('La chaîne du bricolage | Tutoriels et tests d’outillage',
                  'Site officiel de La chaîne du bricolage : tutoriels vidéo gratuits de plomberie, chauffage, rénovation et tests d’outillage pour bricoler soi-même.',
                  header+welcome+sections,base_path,site_url,image=(site_url.rstrip('/')+'/assets/chaine-banniere-couleurs.jpg' if site_url else ''),schema=schema)

def about_page(videos: list[dict], base_path: str, site_url: str) -> str:
    """Informations sur la chaîne, basées sur sa ligne éditoriale et ses vidéos."""
    root_url = site_url.rsplit('a-propos/', 1)[0] if site_url and 'a-propos/' in site_url else ''
    topics = ''.join(
        f'<li><a href="{escape(path_url(base_path, "sujets/" + slug + "/"))}">{escape(label)}</a> : {escape(text)}</li>'
        for label, (slug, text) in TOPICS.items()
    )
    content = f'''<section class="catalog-head"><div class="container">
<nav aria-label="Fil d’Ariane"><a href="{escape(base_path)}">Accueil</a> / À propos</nav>
<span class="overline">LE SITE OFFICIEL</span><h1>À propos de La chaîne du bricolage</h1>
<p>La chaîne du bricolage est une chaîne YouTube francophone de tutoriels de bricolage,
d’astuces pour la maison et de tests d’outillage à main et électroportatif.</p></div></section>
<section class="catalog-section"><div class="container"><article class="video-text">
<h2>Apprendre à bricoler soi-même</h2>
<p>La chaîne aide les débutants et les passionnés à comprendre les travaux, découvrir
les outils et réaliser leurs projets grâce à des démonstrations concrètes. Les tutoriels
alternent avec des présentations d’outillage pour conserver un contenu utile, sans excès promotionnel.</p>
<h2>Explorer nos sujets</h2><ul>{topics}</ul>
<h2>Les vidéos officielles, accessibles au même endroit</h2>
<p>Ce site présente les vidéos publiques de
<a href="{CHANNEL_URL}" target="_blank" rel="noopener noreferrer">La chaîne du bricolage sur YouTube</a>.
Chaque vidéo dispose d’une page et les nouvelles publications sont ajoutées automatiquement.
<a href="{escape(path_url(base_path, 'catalogue/'))}">Parcourir les tutoriels et les Shorts</a>.</p>
<h2>Sécurité et travaux</h2>
<p>Pour intervenir en sécurité, consultez les notices fabricants et les règles applicables.
Les travaux réglementés ou présentant des risques peuvent nécessiter un professionnel qualifié.</p>
<p>Contact : <a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a>.</p>
</article></div></section>'''
    schema = json.dumps({'@context':'https://schema.org','@type':'AboutPage',
        'name':'À propos de La chaîne du bricolage','url':site_url,
        'about':{'@id':root_url+'#publisher' if root_url else '#publisher'},
        'isPartOf':{'@id':root_url+'#website' if root_url else '#website'},
        'inLanguage':'fr-FR'},ensure_ascii=False)
    return layout('À propos de La chaîne du bricolage | Site officiel',
        'Découvrez La chaîne du bricolage, ses tutoriels vidéo gratuits, ses tests d’outillage et ses sujets : plomberie, chauffage et rénovation.',
        content,base_path,site_url,schema=schema)


def catalogue_page(videos: list[dict], base_path: str, site_url: str, slugs: dict | None = None) -> str:
    content = f'''<section class="catalog-head"><div class="container"><span class="overline">VIDÉOS & SHORTS</span><h1>Tous les tutos.<br><em>Au même endroit.</em></h1><p>Recherchez dans toutes les vidéos récupérées depuis la chaîne YouTube. Un nouveau contenu est ajouté automatiquement à chaque synchronisation.</p></div></section><section class="catalog-section"><div class="container">{filters()}{render_grid(videos[:24],base_path,slugs)}<div class="center-action"><button id="more" class="btn btn-dark" type="button" hidden>Afficher plus de vidéos ↓</button></div><div class="catalog-footnote">Les formats courts sont identifiés à partir du titre ou de la durée lorsqu'elle est disponible. Cette distinction ne correspond pas toujours à la classification officielle des Shorts sur YouTube.</div></div></section>'''
    return layout('Toutes les vidéos | La chaîne du bricolage', 'Retrouvez et recherchez tous les tutoriels, les astuces bricolage et les tests d’outillage publiés sur La chaîne du bricolage.', content, base_path, site_url)


def topic_page(category: str, videos: list[dict], base_path: str, site_url: str, slugs: dict | None = None) -> str:
    slug, subtitle = TOPICS[category]
    selection = [v for v in videos if v.get('category') == category]
    guide_feature = ('<p class="guide-feature"><a href="' + escape(path_url(base_path, 'guides/plomberie-multicouche/')) +
                     '">Guide : refaire sa plomberie de maison en multicouche, nourrices et sertissage ↗</a></p>'
                     if category == 'Plomberie' and any(v['id'] == '-rfWTS3UIzE' for v in videos) else '')
    breadcrumb = f'<nav aria-label="Fil d’Ariane"><a href="{escape(base_path)}">Accueil</a> / <a href="{escape(path_url(base_path, "catalogue/"))}">Vidéos</a> / {escape(category)}</nav>'
    content = f'<section class="catalog-head" data-cat="{escape(slug)}"><div class="container">{breadcrumb}<span class="overline">NOS VIDÉOS PAR SUJET</span><h1>{escape(category)}</h1><p>{escape(subtitle)}</p>{guide_feature}<p>{len(selection)} vidéos et Shorts classés dans cette rubrique.</p></div></section><section class="catalog-section"><div class="container">{render_grid(selection, base_path, slugs)}<p><a href="{escape(path_url(base_path, "catalogue/"))}">Voir toutes les vidéos et les autres thèmes ↗</a></p></div></section>'
    schema = json.dumps({'@context':'https://schema.org', '@type':'CollectionPage', 'name':category + ' – La chaîne du bricolage', 'url':site_url, 'description':subtitle, 'inLanguage':'fr-FR'},ensure_ascii=False)
    breadcrumb_schema = {'@context':'https://schema.org','@type':'BreadcrumbList',
        'itemListElement':[
            {'@type':'ListItem','position':1,'name':'Accueil','item':urllib.parse.urljoin(site_url, base_path)},
            {'@type':'ListItem','position':2,'name':category,'item':site_url}
        ]} if site_url else None
    return layout(category + ' : tutoriels et vidéos | La chaîne du bricolage',subtitle,content,base_path,site_url,
                  schema=json.dumps([json.loads(schema), breadcrumb_schema],ensure_ascii=False) if breadcrumb_schema else schema)


def detail_page(v: dict, videos: list[dict], base_path: str, site_url: str, slugs: dict | None = None) -> str:
    slugs = slugs if slugs is not None else assign_slugs(videos)
    description = v['description'].strip() or 'Découvrez la démonstration complète en vidéo sur La chaîne du bricolage.'
    display_title = seo_title(v)
    summary = seo_summary(v)
    topics = documented_points(description)
    questions = search_questions(v)
    hashtags = video_hashtags(v)
    timeline = chapters(description, v['id'])
    full_video = video_reference(description, v['id'], videos)
    topic_href = path_url(base_path, 'sujets/' + topic_slug(v['category']) + '/')
    topic_link = f'<p class="seo-topic-ref">Explorer les autres vidéos : <a href="{escape(topic_href)}">{escape(v["category"])}</a></p>'
    points_html = ('<section class="documented-points"><h2>Dans ce tutoriel</h2><p>Points indiqués dans la description publiée par la chaîne :</p><ul>' + ''.join('<li>' + escape(point) + '</li>' for point in topics) + '</ul></section>') if topics else ''
    timeline_html = ('<section class="documented-chapters"><h2>Chapitres indiqués par la chaîne</h2><ol>' + ''.join(f'<li><a href="{escape(ch["url"])}" target="_blank" rel="noopener noreferrer"><time>{escape(ch["stamp"])}</time> {escape(ch["label"])}</a></li>' for ch in timeline) + '</ol></section>') if timeline else ''
    full_html = (f'<aside class="full-video-link"><strong>Voir le tutoriel complet</strong><p>Cette vidéo courte renvoie à une démonstration plus longue :</p><a href="{escape(path_url(base_path, video_path(full_video, slugs)))}">{escape(seo_title(full_video))} ↗</a></aside>') if full_video else ''
    related = related_videos(v, videos, limit=4)
    iso = v['published']
    schema = {'@context': 'https://schema.org', '@type': 'VideoObject', 'name': v['title'], 'description': shorten(description, 4000), 'thumbnailUrl': [v['thumbnail']], 'embedUrl': f'https://www.youtube-nocookie.com/embed/{v["id"]}', 'sameAs': v['url'], 'inLanguage': 'fr-FR', 'publisher': {'@type': 'Organization', 'name': CHANNEL_NAME, 'sameAs': CHANNEL_URL}}
    if hashtags: schema['keywords'] = [tag.removeprefix('#') for tag in hashtags]
    if iso: schema['uploadDate'] = iso
    if v.get('duration_seconds') is not None: schema['duration'] = f'PT{v["duration_seconds"]}S'
    if timeline:
        schema['hasPart'] = [{'@type': 'Clip', 'name': ch['label'], 'startOffset': ch['start'], 'url': ch['url']} for ch in timeline]
    if site_url:
        schema['mainEntityOfPage'] = site_url
        schema['url'] = site_url
        schema['publisher']['@id'] = urllib.parse.urljoin(site_url, base_path + '#publisher')
    else:
        schema['url'] = v['url']
    question_html = ('<section class="search-questions"><h2>Vos questions sur ce tutoriel</h2>' +
        ''.join('<div class="search-answer"><h3>' + escape(question) + '</h3><p>' + escape(answer) + '</p></div>'
                for question, answer in questions) + '</section>') if questions else ''
    tag_html = ('<section class="video-tags" aria-label="Sujets mentionnés dans la vidéo"><h2>Sujets et hashtags de la vidéo</h2><p>' +
        ' '.join('<span class="topic-tag">' + escape(tag) + '</span>' for tag in hashtags) +
        '</p></section>') if hashtags else ''
    guide_html = (f'<p class="guide-link"><a href="{escape(path_url(base_path, "guides/plomberie-multicouche/"))}">Guide vidéo : apprendre à organiser sa plomberie en multicouche ↗</a></p>'
                  if v['id'] in {'-rfWTS3UIzE', 'X62wo2YUgIA', 'nGJORtAWj3Y'} and any(x['id'] == '-rfWTS3UIzE' for x in videos) else '')
    desc_html = '<p>' + '</p><p>'.join(escape(block).replace('\n', '<br>') for block in re.split(r'\n\s*\n', description[:8000]) if block.strip()) + '</p>'
    enriched = enriched_content(v)
    answer_html = ('<section class="direct-answer"><h2>Réponse directe</h2><p class="seo-summary">'
                   + escape(enriched['answer']) + '</p></section>') if enriched else ''
    steps_html = ('<section class="documented-points"><h2>Étapes du tutoriel</h2><ol>'
                  + ''.join('<li>' + escape(step) + '</li>' for step in enriched['steps'])
                  + '</ol></section>') if enriched else ''
    cluster = cluster_videos(v, videos)
    cluster_html = ('<section class="cluster-links"><h2>À lire aussi : ne plus avoir froid cet hiver</h2><ul>'
                    + ''.join('<li><a href="' + escape(path_url(base_path, video_path(linked, slugs))) + '">'
                              + escape(seo_title(linked)) + '</a></li>' for linked in cluster)
                    + '</ul></section>') if cluster else ''
    breadcrumb_html = f'<nav aria-label="Fil d’Ariane"><a href="{escape(base_path)}">Accueil</a> / <a href="{escape(topic_href)}">{escape(v["category"])}</a> / {escape(display_title)}</nav>'
    content = f'''<section class="detail-head" data-cat="{escape(topic_slug(v['category']))}"><div class="container">{breadcrumb_html}<a class="back-link" href="{escape(path_url(base_path, 'catalogue/'))}">← Retour aux vidéos</a><span class="overline">{escape(v['category'])}{' · FORMAT COURT' if v['short'] else ''}</span><h1>{escape(display_title)}</h1><div class="detail-meta"><span>La chaîne du bricolage</span>{'<span>·</span><span>' + escape(date_fr(iso)) + '</span>' if iso else ''}</div></div></section><section class="detail-body"><div class="container"><div class="player"><iframe src="https://www.youtube-nocookie.com/embed/{escape(v['id'])}?rel=0" title="Regarder : {escape(display_title)}" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe></div><div class="video-layout"><article class="video-text"><span class="overline">À PROPOS DE CETTE VIDÉO</span><h2>Ce que la chaîne présente</h2><p class="seo-summary">{escape(summary)}</p>{answer_html}{steps_html}{points_html}{timeline_html}{full_html}{question_html}{tag_html}{guide_html}{desc_html}{cluster_html}{topic_link}<p>Pour les informations les plus récentes, consultez également la description de la vidéo sur YouTube.</p><a class="btn btn-dark" href="{escape(v['url'])}" target="_blank" rel="noopener noreferrer">Ouvrir sur YouTube ↗</a></article><aside class="side-panel"><span class="overline">À RETENIR</span><h3>Le bricolage en toute confiance</h3><p>Respectez les notices des fabricants, protégez-vous et coupez les alimentations lorsque c'est nécessaire. Certains travaux exigent un professionnel qualifié.</p><a href="{escape(path_url(base_path, 'catalogue/'))}">Explorer d’autres tutoriels ↗</a></aside></div></div></section>{'<section class="related-section"><div class="container"><div class="section-heading"><div><span class="overline">CONTINUER À APPRENDRE</span><h2>À découvrir <em>ensuite</em></h2></div></div>' + render_grid(related,base_path,slugs) + '</div></section>' if related else ''}'''
    breadcrumb_schema = {'@context':'https://schema.org','@type':'BreadcrumbList',
        'itemListElement':[
            {'@type':'ListItem','position':1,'name':'Accueil','item':urllib.parse.urljoin(site_url, base_path)},
            {'@type':'ListItem','position':2,'name':v['category'],'item':urllib.parse.urljoin(site_url, topic_href)},
            {'@type':'ListItem','position':3,'name':display_title,'item':site_url or v['url']}
        ]} if site_url else None
    faq_schema = {'@context':'https://schema.org','@type':'FAQPage',
        'mainEntity':[{'@type':'Question','name':question,
                       'acceptedAnswer':{'@type':'Answer','text':answer}}
                      for question, answer in questions]} if questions else None
    howto_schema = {'@context':'https://schema.org','@type':'HowTo','name':display_title,
        'description':enriched['answer'],
        'step':[{'@type':'HowToStep','position':i+1,'text':step}
                for i, step in enumerate(enriched['steps'])]} if enriched else None
    structured = [item for item in (schema, breadcrumb_schema, faq_schema, howto_schema) if item]
    return layout(f'{display_title} | La chaîne du bricolage', enriched['meta'] if enriched else shorten(summary, 155), content, base_path, site_url, image=v['thumbnail'], schema=json.dumps(structured, ensure_ascii=False), og_type='video.other')


def multicouche_guide_page(videos: list[dict], base_path: str, site_url: str, slugs: dict | None = None) -> str:
    slugs = slugs if slugs is not None else assign_slugs(videos)
    """Guide thématique fondé sur des publications YouTube existantes."""
    titles = {
        '-rfWTS3UIzE': ('1. Préparer et organiser une installation complète',
                       "Conception du réseau, arrivée d’eau, vanne d’arrêt, réducteur de pression, nourrices et distribution des points d’eau : les sujets annoncés par l’auteur."),
        'nGJORtAWj3Y': ('2. Comprendre les éléments d’une plomberie domestique',
                        "Tuyaux, raccords, gaines, fixations, diamètres et évacuations : une présentation générale des équipements."),
        'X62wo2YUgIA': ('3. Découvrir le sertissage multicouche et cuivre',
                        "Démonstrations de sertissage et présentation des sertisseuses, avec des chapitres repérés dans la description de la vidéo."),
    }
    by_id = {v['id']: v for v in videos}
    sections = []
    items = []
    for identifier, (heading, explanation) in titles.items():
        video = by_id.get(identifier)
        if not video:
            continue
        link = path_url(base_path, video_path(video, slugs))
        absolute_link = site_url.rstrip('/').rsplit('/guides/plomberie-multicouche', 1)[0] + '/' + video_path(video, slugs) if site_url else video['url']
        sections.append(f'<article class="guide-video"><h2>{escape(heading)}</h2><p>{escape(explanation)}</p>'
                        f'<a href="{escape(link)}">{escape(seo_title(video))} : voir le tutoriel et sa description ↗</a>'
                        f'<p><a href="{escape(video["url"])}" target="_blank" rel="noopener noreferrer">Regarder sur YouTube ↗</a></p></article>')
        items.append({'@type': 'ListItem', 'position': len(items) + 1,
                      'url': absolute_link, 'name': seo_title(video)})
    guide_video = by_id.get('-rfWTS3UIzE')
    guide_link = path_url(base_path, video_path(guide_video, slugs)) if guide_video else path_url(base_path, 'catalogue/')
    content = f'''<section class="catalog-head"><div class="container">
    <nav aria-label="Fil d’Ariane"><a href="{escape(base_path)}">Accueil</a> /
    <a href="{escape(path_url(base_path, "sujets/plomberie/"))}">Plomberie</a> / Multicouche</nav>
    <span class="overline">GUIDE VIDÉO · PLOMBERIE</span>
    <h1>Comment refaire la plomberie de sa maison en multicouche ?</h1>
    <p>Vous souhaitez préparer un réseau d’eau chaude et d’eau froide, installer des nourrices ou comprendre le sertissage du multicouche ?
    Retrouvez les vidéos complémentaires de La chaîne du bricolage sur ces sujets.</p>
    </div></section><section class="detail-body"><div class="container guide-content">
    <h2>Par où commencer son installation de plomberie ?</h2>
    <p>Pour découvrir l’organisation d’un réseau sanitaire domestique, commencez par
    <a href="{escape(guide_link)}">le tutoriel consacré à l’installation complète en multicouche</a>.
    Vous pourrez ensuite compléter avec les vidéos présentant les équipements et les raccords à sertir.</p>
    {''.join(sections)}
    <section class="search-questions"><h2>Questions fréquentes sur la plomberie multicouche</h2>
    <div class="search-answer"><h3>Comment refaire soi-même la plomberie de sa maison ?</h3>
    <p>La vidéo sur l’installation complète présente la conception du réseau et les composants à prévoir.
    Elle sert de point de départ pour préparer son projet, mais ne remplace pas les notices techniques ni les vérifications adaptées au logement.</p></div>
    <div class="search-answer"><h3>Comment répartir l’eau chaude et l’eau froide avec des nourrices ?</h3>
    <p>Le tutoriel d’installation multicouche aborde l’alimentation des nourrices et la distribution vers les différents points de puisage.
    Le dimensionnement final dépend de l’installation réelle et des prescriptions applicables.</p></div>
    <div class="search-answer"><h3>Où trouver une démonstration de sertissage multicouche ?</h3>
    <p>La vidéo dédiée au sertissage du multicouche et du cuivre contient une partie consacrée au multicouche.
    Vérifiez toujours la compatibilité des raccords, mâchoires et outils ainsi que les instructions des fabricants.</p></div>
    </section><p><a href="{escape(path_url(base_path, "sujets/plomberie/"))}">Explorer tous les tutoriels de plomberie ↗</a></p>
    </div></section>'''
    schema = json.dumps({'@context': 'https://schema.org', '@type': 'CollectionPage',
                         'name': 'Comment refaire la plomberie de sa maison en multicouche ?',
                         'description': 'Sélection de tutoriels de La chaîne du bricolage sur le réseau sanitaire en multicouche, les nourrices et le sertissage.',
                         'url': site_url, 'inLanguage': 'fr-FR',
                         'mainEntity': {'@type': 'ItemList', 'itemListElement': items}},
                        ensure_ascii=False)
    return layout('Plomberie multicouche maison : installation, nourrices et sertissage | La chaîne du bricolage',
                  'Comment préparer sa plomberie en multicouche ? Tutoriels vidéo sur le réseau eau chaude et froide, les nourrices, les raccords et le sertissage.',
                  content, base_path, site_url, schema=schema)


def build(videos: list[dict], site_url: str, slug_registry_path: Path | None = None) -> None:
    if OUTPUT.exists(): shutil.rmtree(OUTPUT)
    OUTPUT.mkdir(parents=True)
    shutil.copytree(ROOT / 'assets', OUTPUT / 'assets', dirs_exist_ok=True)
    (OUTPUT / '.nojekyll').write_text('', encoding='utf-8')
    # Conserver les vérifications Google et Bing à chaque régénération automatique.
    for filename in ('googlefd66cc36e99efde5.html', 'BingSiteAuth.xml', 'a0e21430e607e359e7b289360c1db2be.txt'):
        verification = ROOT / filename
        if verification.is_file():
            shutil.copy2(verification, OUTPUT / filename)
    base_path = '/' + urllib.parse.urlparse(site_url).path.strip('/') + '/' if site_url and urllib.parse.urlparse(site_url).path.strip('/') else '/'
    # Adresses avec mots-clés, figées dans data/slugs.json : un titre
    # modifié ensuite ne change plus l'URL de la page. Le générateur met le
    # registre à jour dans le dépôt de travail ; pour le commiter
    # automatiquement, le workflow doit ajouter data/slugs.json à son git add.
    registry = {}
    if slug_registry_path is not None and slug_registry_path.is_file():
        try:
            loaded = json.loads(slug_registry_path.read_text(encoding='utf-8'))
            if isinstance(loaded, dict):
                registry = {str(k): str(val) for k, val in loaded.items()}
        except (ValueError, OSError):
            registry = {}
    slugs = assign_slugs(videos, registry)
    if slug_registry_path is not None:
        merged_registry = dict(registry)
        merged_registry.update(slugs)
        serialized_registry = json.dumps(merged_registry, ensure_ascii=False, indent=2, sort_keys=True) + '\n'
        slug_registry_path.parent.mkdir(parents=True, exist_ok=True)
        if not slug_registry_path.is_file() or slug_registry_path.read_text(encoding='utf-8') != serialized_registry:
            slug_registry_path.write_text(serialized_registry, encoding='utf-8')
    def absolute(rel=''):
        return site_url.rstrip('/') + '/' + rel if site_url else ''
    (OUTPUT / 'index.html').write_text(homepage(videos, base_path, absolute(), slugs), encoding='utf-8')
    (OUTPUT / 'catalogue').mkdir()
    (OUTPUT / 'catalogue' / 'index.html').write_text(catalogue_page(videos, base_path, absolute('catalogue/'), slugs), encoding='utf-8')
    (OUTPUT / 'a-propos').mkdir()
    (OUTPUT / 'a-propos' / 'index.html').write_text(about_page(videos, base_path, absolute('a-propos/')), encoding='utf-8')
    has_multicouche_guide = any(v['id'] == '-rfWTS3UIzE' for v in videos)
    if has_multicouche_guide:
        guide_folder = OUTPUT / 'guides' / 'plomberie-multicouche'
        guide_folder.mkdir(parents=True)
        (guide_folder / 'index.html').write_text(
            multicouche_guide_page(videos, base_path, absolute('guides/plomberie-multicouche/'), slugs), encoding='utf-8')
    topics_folder = OUTPUT / 'sujets'
    topics_folder.mkdir()
    for topic, (slug, _) in TOPICS.items():
        folder = topics_folder / slug
        folder.mkdir()
        (folder / 'index.html').write_text(topic_page(topic, videos, base_path, absolute('sujets/' + slug + '/'), slugs), encoding='utf-8')
    data_dir = OUTPUT / 'data'
    data_dir.mkdir()
    public_videos = [dict(v, seo_title=seo_title(v), seo_summary=seo_summary(v), slug=slugs[v['id']]) for v in videos]
    (data_dir / 'videos.json').write_text(json.dumps(public_videos, indent=2, ensure_ascii=False), encoding='utf-8')
    urls = [(absolute(), None), (absolute('catalogue/'), None)] if site_url else []
    for v in videos:
        uri = video_path(v, slugs)
        directory = OUTPUT / 'videos' / slugs[v['id']]
        directory.mkdir(parents=True)
        (directory / 'index.html').write_text(detail_page(v, videos, base_path, absolute(uri), slugs), encoding='utf-8')
        # Ancienne adresse /videos/<identifiant YouTube>/ : redirection
        # permanente côté navigateur vers la nouvelle adresse avec mots-clés.
        if slugs[v['id']] != v['id']:
            legacy = OUTPUT / 'videos' / v['id']
            legacy.mkdir(parents=True)
            (legacy / 'index.html').write_text(
                redirect_page(path_url(base_path, uri), absolute(uri), seo_title(v)),
                encoding='utf-8')
        if site_url: urls.append((absolute(uri), v.get('published', '')[:10]))
    if site_url:
        pages = [
            f'<url><loc>{escape(absolute())}</loc></url>',
            f'<url><loc>{escape(absolute("catalogue/"))}</loc></url>',
             f'<url><loc>{escape(absolute("a-propos/"))}</loc></url>',
            *(f'<url><loc>{escape(absolute("sujets/" + slug + "/"))}</loc></url>' for slug, _ in TOPICS.values()),
            *([f'<url><loc>{escape(absolute("guides/plomberie-multicouche/"))}</loc></url>'] if has_multicouche_guide else []),
        ]
        for v in videos:
            url = absolute(video_path(v, slugs))
            date = v.get('published') or ''
            lastmod = f'<lastmod>{escape(date[:10])}</lastmod>' if re.match(r'^\d{4}-\d{2}-\d{2}', date) else ''
            pub = f'<video:publication_date>{escape(date)}</video:publication_date>' if date else ''
            secs = v.get('duration_seconds')
            duration = f'<video:duration>{secs}</video:duration>' if secs is not None and 1 <= secs <= 28800 else ''
            video = (
                '<video:video>'
                f'<video:thumbnail_loc>{escape(v["thumbnail"])}</video:thumbnail_loc>'
                f'<video:title>{escape(shorten(v["title"], 100))}</video:title>'
                f'<video:description>{escape(shorten(v["description"] or v["title"], 1900))}</video:description>'
                f'<video:player_loc allow_embed="yes">{escape("https://www.youtube-nocookie.com/embed/" + v["id"])}</video:player_loc>'
                f'{pub}{duration}'
                '</video:video>'
            )
            pages.append(f'<url><loc>{escape(url)}</loc>{lastmod}{video}</url>')
        sitemap = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
            'xmlns:video="http://www.google.com/schemas/sitemap-video/1.1">\n'
            + '\n'.join(pages)
            + '\n</urlset>\n'
        )
        (OUTPUT / 'sitemap.xml').write_text(sitemap, encoding='utf-8')
    (OUTPUT / 'robots.txt').write_text('User-agent: *\nAllow: /\n' + (f'Sitemap: {absolute("sitemap.xml")}\n' if site_url else ''), encoding='utf-8')
    def feed_entry(v):
        page_url = absolute(video_path(v, slugs)) if site_url else v['url']
        return ('<entry><title>' + escape(v['title']) + '</title><id>' + escape(v['url']) + '</id>'
                '<link href="' + escape(page_url) + '"/>'
                '<link rel="alternate" type="text/html" href="' + escape(v['url']) + '"/>'
                '<updated>' + escape(v['published'] or '2026-01-01T00:00:00Z') + '</updated>'
                '<summary>' + escape(shorten(v['description'], 600)) + '</summary></entry>')
    entries = ''.join(feed_entry(v) for v in videos[:50])
    feed = '<?xml version="1.0" encoding="UTF-8"?><feed xmlns="http://www.w3.org/2005/Atom"><title>La chaîne du bricolage — nouvelles vidéos</title><id>' + escape(CHANNEL_URL) + '</id><updated>' + dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace('+00:00','Z') + '</updated>' + entries + '</feed>'
    (OUTPUT / 'feed.xml').write_text(feed, encoding='utf-8')
    print(f'Site généré : {len(videos)} vidéos, base : {base_path}, destination : {OUTPUT}')


def inferred_url() -> str:
    env_url = os.environ.get('SITE_URL', '').strip()
    if env_url:
        parsed = urllib.parse.urlparse(env_url)
        if parsed.scheme not in {'http', 'https'} or not parsed.netloc:
            raise ValueError('SITE_URL doit être une URL http(s) complète.')
        return env_url.rstrip('/') + '/'
    repo = os.environ.get('GITHUB_REPOSITORY', '').strip()
    if '/' in repo:
        owner, name = repo.split('/', 1)
        base = f'https://{owner}.github.io/'
        return base if name.lower() == f'{owner.lower()}.github.io' else base + urllib.parse.quote(name) + '/'
    return ''


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--offline', action='store_true', help='Ne pas accéder à YouTube : créer la prévisualisation à partir du catalogue local.')
    parser.add_argument('--site-url', default=None, help='URL publique complète du site (GitHub Pages, domaine propre...)')
    args = parser.parse_args()
    global CHANNEL_ID, FEED_URL
    resolved = resolve_channel_id() if not args.offline else CHANNEL_ID
    if resolved != CHANNEL_ID:
        print(f'Identifiant YouTube corrigé depuis le profil officiel : {CHANNEL_ID} -> {resolved}')
        CHANNEL_ID = resolved
        FEED_URL = f'https://www.youtube.com/feeds/videos.xml?channel_id={CHANNEL_ID}'
    current = []
    if ARCHIVE.exists():
        try: current = json.loads(ARCHIVE.read_text(encoding='utf-8'))
        except (ValueError, OSError) as exc: raise RuntimeError('Catalogue local invalide : ' + str(exc))
    incoming = []
    api_count = None
    if not args.offline:
        key = os.environ.get('YOUTUBE_API_KEY', '').strip()
        if key:
            try:
                incoming = fetch_complete_catalog(key)
                api_count = len(incoming)
                print(f'Import officiel complet YouTube : {api_count} vidéos')
            except Exception as exc:
                print(f'::warning title=Import historique YouTube incomplet::La clé API est présente, mais l’import officiel a échoué : {exc}', file=sys.stderr)
                print(f'API YouTube indisponible, repli sur le flux : {exc}', file=sys.stderr)
        else:
            print('::notice title=Importer les anciennes vidéos::Configurer le secret YOUTUBE_API_KEY pour récupérer tout l’historique.')
        try:
            incoming = merge(incoming, fetch_rss())
            print(f'Flux YouTube actualisé : {len(incoming)} entrées')
        except Exception as exc:
            if not incoming and not current: raise
            print(f'Flux indisponible : conservation du catalogue existant ({exc})', file=sys.stderr)
    result = merge(current, incoming)
    ARCHIVE.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    if not ARCHIVE.exists() or ARCHIVE.read_text(encoding='utf-8') != serialized:
        ARCHIVE.write_text(serialized, encoding='utf-8')
    build(result, (args.site_url if args.site_url is not None else inferred_url()).strip(), slug_registry_path=ROOT / 'data' / 'slugs.json')
    print(f'Catalogue du site : {len(result)} vidéos et Shorts enregistrés')
    summary_path = os.environ.get('GITHUB_STEP_SUMMARY', '')
    if summary_path:
        if api_count is not None:
            import_status = f'✅ Import de la chaîne publique par API réussi : {api_count} vidéos renvoyées'
        elif os.environ.get('YOUTUBE_API_KEY', '').strip():
            import_status = '⚠️ La clé API est configurée, mais l’import historique a échoué. Le flux RSS et le catalogue précédent sont conservés.'
        else:
            import_status = '⏳ Import historique non activé : renseigner le secret YOUTUBE_API_KEY. Seules les publications récentes sont récupérées.'
        with open(summary_path, 'a', encoding='utf-8') as summary:
            summary.write('### La chaîne du bricolage — mise à jour du catalogue\n')
            summary.write(f'- Vidéos et Shorts enregistrés : **{len(result)}**\n')
            summary.write(f'- {import_status}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
