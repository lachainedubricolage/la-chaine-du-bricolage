# La chaîne du bricolage — Site web officiel
Site créé avec les couleurs, le logo et la bannière de **La chaîne du bricolage**. La page publique est publiée sur GitHub Pages.

## Fonctionnement
Le programme **.github/workflows/site-auto.yml** synchronise la chaîne YouTube environ toutes les six heures et lors des modifications du dépôt. Le script **scripts/build_site.py** ajoute au catalogue **data/catalogue.json** les nouvelles vidéos découvertes, puis régénère le dossier **site/** et le publie automatiquement sur GitHub Pages.

- Adresse : https://lachainedubricolage.github.io/la-chaine-du-bricolage/
- Chaîne : https://www.youtube.com/@Lachainedubricolage
- Synchronisation sans clé : les quinze dernières vidéos du flux RSS YouTube et conservation de celles déjà récupérées.
- Historique complet (facultatif) : configurer un secret GitHub Actions nommé `YOUTUBE_API_KEY` après activation de la YouTube Data API v3 dans Google Cloud.
- Les Shorts sont détectés par les mots-clés et, lorsque l'API est configurée, par leur durée. Le classement peut être approximatif.

## Première publication
1. **Settings → Pages → Source : GitHub Actions**.
2. **Actions → Site — mise à jour YouTube et publication → Run workflow** pour lancer la première synchronisation.
3. Vérifier qu'un voyant vert de succès apparaît et ouvrir l'adresse Pages ci-dessus.
4. Si la récupération du flux YouTube échoue, consulter les logs de l'étape « Synchroniser YouTube et fabriquer le site » et relancer.

## Structure
- `assets/` : fichiers du design et de la chaîne.
- `data/catalogue.json` : archive des vidéos.
- `scripts/build_site.py` : synchronisation RSS / API et génération.
- `site/` : fichiers publics générés pour GitHub Pages.
- `tests/test_site.py` : tests unitaires.
- `.github/workflows/site-auto.yml` : automatisation de mise à jour et publication.

La maquette `apercu-local.html` est conservée à titre de référence. Elle n'est pas le site publié et contient des cartes d'exemple.

Le programme utilise seulement des métadonnées YouTube publiques. Les vidéos sont hébergées sur YouTube.
## Import de toutes les anciennes vidéos et Shorts (une fois)

1. Ouvrir [Google Cloud Console](https://console.cloud.google.com/projectcreate), créer un projet (« Site chaîne du bricolage ») et le sélectionner.
2. Ouvrir la [bibliothèque YouTube Data API v3](https://console.cloud.google.com/apis/library/youtube.googleapis.com) et cliquer sur **Activer**.
3. Ouvrir [Identifiants](https://console.cloud.google.com/apis/credentials) et choisir **Créer des identifiants → Clé API**. Copier la clé sans la publier.
4. Dans Google Cloud, limiter de préférence la clé dans **Restrictions relatives aux API** à **YouTube Data API v3**. Comme le programme s'exécute sur GitHub Actions et non dans un navigateur fixe, éviter une restriction par référent HTTP qui empêcherait le script de fonctionner.
5. Sur GitHub : [Settings → Secrets and variables → Actions](https://github.com/lachainedubricolage/la-chaine-du-bricolage/settings/secrets/actions) → **New repository secret**. Nom exact : `YOUTUBE_API_KEY` ; valeur : la clé Google. Enregistrer. Ne jamais la coller dans un fichier du dépôt ni dans un message.
6. Dans [Actions](https://github.com/lachainedubricolage/la-chaine-du-bricolage/actions/workflows/site-auto.yml), sélectionner « Site — mise à jour YouTube et publication » et cliquer sur **Run workflow**. Le rapport d'exécution affiche le nombre de vidéos récupérées. Si aucun rapport d'import complet n'apparaît, vérifier les étapes et la clé.

L'import lit la playlist publique des mises en ligne de la chaîne et récupère les métadonnées des vidéos par lots. Les vidéos privées ne sont pas affichées. Le classement des Shorts par durée est indicatif : une vidéo courte n'est pas automatiquement un Short au sens de YouTube. Le script conserve les vidéos précédemment enregistrées si l'API est momentanément indisponible.


## Référencement Google, Bing et recherche IA

- Le lecteur YouTube est présent dans le HTML de chaque vidéo (iframe), sans clic initial.
- Chaque page utilise une URL canonique, les métadonnées VideoObject avec les données YouTube, et des instructions d'indexation ouvertes.
- Le sitemap.xml est enrichi avec la section video:video : titre, description, miniature, date, durée et URL du lecteur. Il est régénéré automatiquement.
- Les descriptions proviennent de YouTube. Aucun conseil technique n'est inventé par le site.
- La découverte par Google ou les agents IA dépend des moteurs et n'est pas une garantie de classement ou de recommandation.

### Pour valider l'indexation (action du propriétaire)
1. Google Search Console : https://search.google.com/search-console/welcome → ajouter la propriété avec le préfixe `https://lachainedubricolage.github.io/la-chaine-du-bricolage/` et suivre la validation Google.
2. Dans Search Console, aller dans **Sitemaps** et soumettre `https://lachainedubricolage.github.io/la-chaine-du-bricolage/sitemap.xml`.
3. Bing Webmaster Tools : https://www.bing.com/webmasters/ → importer la propriété Google Search Console ou vérifier la propriété, puis soumettre le même sitemap.
4. Ajouter le lien du site dans les liens de la chaîne YouTube et les descriptions des vidéos concernées.
5. Vérifier le rapport Vidéos, les impressions et les clics dans Search Console ; aucune indexation n'est garantie.

**Attention** : un fichier robots.txt placé sous `/la-chaine-du-bricolage/` n'a pas l'autorité sur le robots.txt du domaine racine `github.io` ; les directives `meta robots` de chaque page restent utiles.


## V3 — référencement et visibilité

La nouvelle version produit automatiquement des pages de sujets, des liens entre vidéos et des présentations basées uniquement sur les métadonnées publiées par la chaîne.

- Pages par thème dans /sujets/ : chauffage, plomberie, électricité, rénovation, tests et outillage, conseils et astuces.
- Titres SEO plus lisibles sans modification du titre original sur YouTube.
- Sommaire des points annoncés dans les descriptions et chapitres horodatés uniquement lorsqu'ils sont fournis par l'auteur.
- Liens vers d'autres vidéos pertinentes et vers un tutoriel complet lorsque le Short le référence explicitement.
- Mise à jour automatique des sitemaps et données structurées ; les adresses existantes restent stables.

### IndexNow

Une clé publique de contrôle IndexNow est hébergée dans le sous-dossier du site. Le programme scripts/indexnow.py signale seulement les adresses réellement nouvelles ou modifiées, après publication, en se servant de data/indexnow-state.json pour éviter les répétitions. Une réponse HTTP 200/202 indique la réception par IndexNow, pas l'indexation. Si Bing refuse la clé sous le domaine partagé github.io, le site reste publié et une alerte apparaît dans les journaux.

### Mesure des visites : option Cloudflare Web Analytics

L'intégration gratuite est préparée mais inactive sans jeton Cloudflare. Pour l'activer :
1. Sur https://dash.cloudflare.com/ ouvrir Web Analytics et ajouter le site lachainedubricolage.github.io (le site reste hébergé sur GitHub Pages).
2. Copier uniquement le token de 32 caractères hexadécimaux du snippet data-cf-beacon.
3. Sur GitHub ouvrir Settings > Secrets and variables > Actions > Variables et créer une variable nommée CF_WEB_ANALYTICS_TOKEN, contenant le token.
4. Relancer le workflow ou attendre une synchronisation. Le script Web Analytics sera inclus automatiquement dans les pages.
5. Examiner les sources de trafic dans Cloudflare, Google Search Console et Bing Webmaster Tools. Certains assistants IA ou applications ne transmettent aucun référent : les visites IA ne sont donc pas toutes identifiables.
6. Mettre à jour si nécessaire les informations aux visiteurs relatives aux statistiques selon la réglementation applicable.

### Interventions encore nécessaires dans les comptes externes

- Confirmer l'indexation dans Search Console et Bing Webmaster Tools.
- Ajouter l'URL du site dans les liens YouTube Studio ainsi que dans les descriptions de vidéos pertinentes et sur Facebook/Instagram.
- Fournir des transcriptions ou sous-titres vérifiés si l'on souhaite des fiches tutoriels contenant les étapes complètes réellement filmées.
- Les moteurs de recherche et assistants IA décident seuls des contenus qu'ils indexent ou recommandent.

## V4 — recherche naturelle et tutoriels détaillés (novembre 2026)

- Chaque fiche reprend les **hashtags réellement présents** dans sa description ou son titre YouTube (au maximum huit, sans bourrage artificiel).
- Pour les tutoriels dont les descriptions ont été contrôlées, la fiche ajoute des **questions-réponses éditoriales vérifiées**. Aucune question n’est ajoutée automatiquement à partir de suppositions sur les images.
- Le **guide « Plomberie multicouche maison »** dans `/guides/plomberie-multicouche/` regroupe la vidéo d'installation sanitaire complète, la présentation de la plomberie domestique et le tutoriel de sertissage, avec des liens vers les vidéos et leurs fiches. Il figure aussi dans les liens de l'accueil, du thème plomberie et du sitemap lorsque la vidéo principale est dans le catalogue.
- Les fiches vidéo conservent le lecteur intégré, la description de l'auteur, les chapitres réellement publiés et les données structurées VideoObject ; les hashtags publiés figurent également dans le champ `keywords` des métadonnées structurées.
- Le système de mise à jour toutes les six heures continue à fonctionner sans intervention : les nouvelles vidéos sont ajoutées, mais **des questions techniques spécifiques ne sont pas inventées** pour celles dont le contenu n'a pas été vérifié.
- Les hashtags ne garantissent pas la visibilité. La bonne indexation dépend des moteurs et la pertinence des résultats dépend de leurs systèmes de classement ; aucun assistant IA n'est obligé de recommander ces vidéos.

Pour enrichir de nouveaux tutoriels avec des questions précises, examiner la vidéo ou une transcription vérifiée, puis compléter `SEARCH_QUESTIONS` dans `scripts/seo_content.py`.

## V5 — métadonnées sociales et questions-réponses structurées (décembre 2026)

- Pages vidéo : type Open Graph `video.other`, balises Twitter Card complètes (titre, description, image) et fil d'Ariane visible (Accueil / sujet / vidéo).
- Toutes les pages ont une image de partage Open Graph : la miniature pour les vidéos, la bannière de la chaîne par défaut (catalogue, à propos, sujets, guide).
- Les questions-réponses éditoriales déjà vérifiées (`SEARCH_QUESTIONS`) sont aussi publiées en données structurées FAQPage, sans ajout de contenu.
- Le flux Atom renvoie désormais vers la page du site de chaque vidéo, le lien YouTube restant en lien alternatif.
- Les adresses des pages vidéo (`/videos/<identifiant YouTube>/`) sont inchangées dans cette version : un passage à des adresses avec mots-clés (avec redirections depuis les anciennes adresses) reste une décision séparée du propriétaire.

## V6 — refonte design (décembre 2026)

- Nouvelle identité visuelle plus sérieuse et premium, aux couleurs de la chaîne (bleu nuit, bleu atelier, orange) : en-tête et pied de page bleu nuit, héros d'accueil en panneau dégradé avec la dernière vidéo mise en avant, tuiles de sujets, cartes vidéo avec ombres, badge de catégorie sur la miniature et effet de survol.
- Pages catalogue, sujets et vidéo : bandeau de titre bleu nuit, lecteur vidéo mis en valeur, article plus lisible (résumé encadré, points, chapitres et questions-réponses en cartes), panneau latéral fixe sur ordinateur.
- Liens YouTube, Instagram et Facebook dans le pied de page, également déclarés dans les données structurées `sameAs` de l'accueil.
- Aucun contenu, aucune adresse, aucun titre ni aucune métadonnée SEO n'est modifié : seule la présentation change, plus le badge de catégorie et les liens sociaux. CSS seul, sans dépendance externe ; responsive mobile, contrastes et focus visibles, animations désactivées si `prefers-reduced-motion`.

### V6.1 — couleurs « miniatures » (décembre 2026)

Retour de Luigi sur la V6 : trop bleu/orange, trop fade. La structure V6 est
conservée, mais la palette devient vive et saturée, inspirée des miniatures
YouTube de la chaîne : dégradés bleu électrique → orange → rouge sur l'accueil,
une couleur forte par sujet (chauffage rouge-orange, plomberie cyan, électricité
jaune, rénovation vert, tests & outillage violet, conseils rose) appliquée aux
tuiles sujets, badges des cartes, bordures et ombres au survol, en-têtes de
pages sujets et vidéo. Attribut `data-cat` ajouté aux cartes, tuiles et en-têtes
pour porter ce code couleur (générateur et recherche du catalogue).

## V7 — adresses avec mots-clés et maillage chauffage (décembre 2026)

- Les pages vidéo vivent désormais sous `/videos/<mots-clés-du-titre>/`
  (ex. `/videos/radiateur-qui-chauffe-mal-3-verifications-a-faire/`) au lieu de
  `/videos/<identifiant YouTube>/`. Chaque ancienne adresse sert une page de
  redirection immédiate (canonical + `noindex, follow` + rafraîchissement),
  GitHub Pages ne permettant pas de vraie redirection 301.
- L'adresse est figée dans `data/slugs.json` (les 67 vidéos actuelles y sont
  déjà) : un titre YouTube modifié ensuite ne change plus l'URL. Les
  collisions reçoivent un suffixe `-2`, `-3`… Pour figer aussi les futures
  vidéos automatiquement, ajouter `data/slugs.json` à la ligne `git add`
  du workflow `.github/workflows/site-auto.yml` (modification à faire par le
  propriétaire : l'intégration Muse n'a pas le droit d'écrire les workflows).
  En attendant, leur adresse est recalculée de façon déterministe depuis le
  titre à chaque génération.
- Sitemap (et sitemap vidéo), flux Atom, liens internes, recherche du
  catalogue et notifications IndexNow utilisent les nouvelles adresses ;
  IndexNow signale aussi les anciennes pour faire constater les redirections.
- Fiches enrichies purge / pression de chaudière / boudin de porte dès leur
  synchronisation : réponse directe, étapes numérotées, FAQ et données
  structurées HowTo, à partir des textes éditoriaux vérifiés. Diagnostic
  purge : froid en haut / chaud en bas = air piégé ; chaud en haut / froid
  en bas = embouage.
- Maillage « ne plus avoir froid » entre radiateur qui chauffe mal, embouage,
  purge, pression et boudin, plus une section guides chauffage sur l'accueil.
- Après fusion : resoumettre `sitemap.xml` dans Google Search Console et
  Bing Webmaster Tools pour accélérer la prise en compte des nouvelles URL.

<!-- Relance de la régénération du site le 13 décembre 2026 au soir, après les échecs de publication SEO V7 (tests, vérification Cloudflare, puis déploiement Pages). -->

<!-- Relance de la synchronisation YouTube le 16 décembre 2026 au matin : les vidéos publiées le 15 décembre n'étaient pas encore récupérées, le dernier run planifié réussi datant du 15 décembre à 14h04. -->
