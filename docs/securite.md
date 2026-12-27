# Comptes et sécurité (application web)

L'application web (Docker) demande maintenant une connexion. L'application de bureau (Windows, macOS,
Linux) n'en demande pas : elle n'écoute que sur l'ordinateur lui-même.

## Fonctionnement

1. N'importe qui peut **demander un compte** : nom, courriel, mot de passe et **raison de la demande**.
2. La demande reste **en attente** ; la personne ne peut rien voir ni faire.
3. Un administrateur ouvre **Utilisateurs** (menu de gauche, avec le nombre de demandes en attente),
   lit la raison, puis **approuve** ou **refuse** (avec un motif facultatif que la personne verra).
4. Une fois approuvée, la personne reçoit **sa propre banque de questions**, copiée de la banque de départ.
   Elle configure son établissement, ses professeurs et ses cours au premier accès.

L'administrateur peut aussi désactiver ou réactiver un compte, nommer d'autres administrateurs,
donner un **mot de passe temporaire** (mot de passe oublié) et supprimer un compte refusé.
Chacun change son mot de passe dans **Paramètres → Mon compte**.

## Comptes étudiants

1. À la création d'un compte, on choisit **Enseignant** ou **Étudiant**. L'étudiant donne son prénom, son nom, son
   numéro d'admission (DA), son enseignant, un courriel et un mot de passe. Le nom des enseignants de ce serveur est
   donc visible sans connexion, dans ce formulaire (le nom seulement, pas le courriel).
2. Le compte s'ouvre, mais il ne montre rien : l'**enseignant choisi** doit accepter la demande dans **Étudiants**, en
   indiquant le cours et le groupe. Un administrateur ou un collègue ne voit pas ces demandes et ne peut pas les
   accepter à sa place. Un étudiant qui a plusieurs enseignants fait une demande à chacun.
3. L'étudiant consulte son horaire, les notes **publiées** (Notes → l'évaluation → *Publier les notes*) et sa copie
   corrigée, avec ses commentaires audio à écouter sur place. Il ne peut rien modifier, sauf son mot de passe.
4. L'accès se ferme 30 jours après la fin de la session (période d'examens comprise), ou dès que l'enseignant le
   retire. Le compte peut servir à la session suivante avec une nouvelle demande. Un compte inutilisé et sans aucun
   cours ouvert depuis 180 jours est supprimé.

**Ce qui garde chaque étudiant dans ses propres données** : le serveur refuse à un compte étudiant toutes les adresses
de l'API sauf `/api/etudiant/` et sa session. Ces adresses ne reçoivent jamais de nom ni de DA : la ligne de
l'étudiant est cherchée à chaque demande dans les évaluations de ses enseignants, par DA, ou par nom complet quand la
ligne n'a pas de DA et que personne d'autre ne porte ce nom. Le courriel n'étant pas vérifié, c'est l'enseignant qui
confirme l'identité en acceptant : l'application l'avertit si le nom ou le DA contredit ses notes.

Mot de passe oublié : un administrateur en donne un temporaire (**Utilisateurs → Étudiants**).

## Premier administrateur

Au choix :

- **Dans le navigateur** : au premier démarrage, le serveur affiche un code de configuration.
  ```
  docker compose logs examgen
  ```
  Ouvrez l'application, entrez ce code, votre nom, votre courriel et votre mot de passe.
- **Par le fichier `.env`** : `EXAMGEN_ADMIN_EMAIL` et `EXAMGEN_ADMIN_PASSWORD` (10 caractères minimum).
  Retirez le mot de passe du fichier une fois le compte créé.
- **En ligne de commande** :
  ```
  docker compose exec -u examgen examgen examgen create-admin --email vous@cegep.qc.ca
  ```
  (sert aussi à redevenir administrateur si vous avez perdu l'accès).

Le premier administrateur garde la banque qui était déjà dans `mes_examens` : aucune donnée n'est déplacée.
Les banques des autres enseignants sont dans `mes_examens/users/<numéro>/`.

## Partage de questions

Chaque enseignant peut partager, depuis **Bibliothèque** :
- une question (bouton **Partager** sur la carte) ou **toute sa banque** (bouton en haut) ;
- avec **tous les utilisateurs** approuvés ou avec **certaines personnes** choisies dans une liste.

Les questions reçues apparaissent sous **Partagées avec moi**, en lecture seule, avec le nom de l'auteur.
On peut les **copier dans sa banque** pour les modifier. Dans **Générer**, l'interrupteur
**Questions partagées** permet de piger aussi dans ces questions (désactivé par défaut).
Arrêter un partage retire l'accès immédiatement. Les copies identiques à la banque de départ ne sont pas
répétées quand une banque entière est partagée.

## Équipes (cours donné à plusieurs)

Une équipe a sa propre bibliothèque, `<EXAM_APP_HOME>/equipes/<id>/`, que tous ses membres peuvent modifier. Un
responsable ajoute ou retire des membres ; un membre retiré perd l'accès immédiatement.

- **Notes, corrections et copies numérisées** : jamais communes. Elles sont dans `equipes/<id>/membres/u<id>/`, et
  l'application ne les montre qu'à l'enseignant qui les a faites. Qui quitte l'équipe n'y a plus accès.
- **Modifications simultanées** : un enregistrement fait à partir d'une version dépassée est refusé, avec le nom du
  collègue ; on choisit alors de remplacer sa version ou non.
- **Suppression d'une équipe** : ses fichiers sont mis de côté dans `equipes/.archives/`, pas effacés.
- La synchronisation avec l'application de bureau porte sur la banque personnelle, pas sur les équipes.

## Banque commune

Pour une seule banque commune à tous (département), mettez `EXAMGEN_LIBRARY_MODE=shared` dans `.env`.

## App de bureau reliée au serveur

Dans l'application de bureau, *Paramètres → Serveur du cégep* se connecte à ce serveur avec le compte de
l'enseignant. Le mot de passe sert une fois ; l'ordinateur garde seulement le cookie de session (fichier
`.serveur.json` de la bibliothèque, lisible par l'utilisateur seulement), comme un navigateur. Les échanges passent
par `GET/POST /api/sync/archive` (le travail de l'enseignant connecté, jamais celui d'un autre) et
`GET /api/sync/colleagues` (seulement les questions que des collègues lui partagent). La synchronisation n'efface
rien. Les routes `/api/remote/*`, qui font appeler une adresse choisie par l'utilisateur, n'existent que sans
comptes (application de bureau) : sur un serveur avec comptes, elles répondent 404.

## Identité du cégep

`/api/public/branding` (nom, logo, thème par défaut, texte d'accueil) se lit sans connexion, pour la page de
connexion ; seul un administrateur le modifie. Un logo SVG avec du script est refusé.

## Ce qui protège l'application

| Sujet | Mesure |
|---|---|
| Mots de passe | Argon2id (argon2-cffi), 10 caractères minimum ; jamais stockés en clair |
| Sessions | Jeton aléatoire de 256 bits dans un témoin `HttpOnly`, `SameSite=Lax`, `Secure` en HTTPS ; seul son empreinte SHA-256 est stockée ; expiration après 24 h d'inactivité et 7 jours au maximum ; fermées à la désactivation du compte ou au changement de mot de passe |
| CSRF | Jeton lié à la session, exigé dans l'en-tête `X-CSRF-Token` de chaque écriture ; requêtes d'une autre origine refusées |
| Force brute | 8 essais ratés par compte et 30 par adresse IP par 15 min ; 5 demandes de compte par IP par heure ; réponse 429 |
| Découverte de comptes | Même réponse pour une adresse déjà inscrite ; temps de réponse identique pour un courriel inconnu |
| Accès | Toute l'API exige une session approuvée ; l'écran Utilisateurs exige le rôle administrateur ; chaque enseignant n'accède qu'à sa banque et aux questions qu'on lui a partagées |
| LaTeX | Le serveur choisit le moteur (le chemin LaTeX des Paramètres est ignoré), pas d'exécution de commandes arbitraires (`shell_escape=p`) et aucune lecture ni écriture hors du dossier de compilation (`openin_any=p`, `openout_any=p`) |
| Code et documents non fiables | Une scène manim est du code Python (écrit par l'IA ou un enseignant) et un document Office téléversé (.pptx, .odp, .doc, .odt) peut être piégé : ni l'un ni l'autre n'est traité dans le conteneur de l'application. Le service `isolation` de `docker-compose.yml` rend les vidéos et fait les conversions LibreOffice dans un conteneur à part : aucun accès au réseau (réseau Docker interne que seule l'application joint), aucune donnée des enseignants ni des comptes, système en lecture seule, aucun privilège, mémoire (2 Go), processeurs (1 par défaut, `EXAMGEN_ISOLATION_CPUS`) et processus (256) limités. Sans ce service, le mode Vidéo est indisponible et les diapositives se téléversent en PDF |
| Liens élèves | Signés par le serveur ; ils cessent de fonctionner après la dernière date de l'échéancier (examens finaux compris). Un lien copié hors d'un échéancier suit le dernier échéancier du cours (6 mois s'il n'y en a aucun). Les liens faits avant cette mise à jour n'ont pas de date : supprimez `mes_examens/.slides-secret` pour les annuler tous (les nouveaux liens se régénèrent) |
| Notes de cours | Désactivées par défaut ; un administrateur les active dans *Utilisateurs* (`.examgen/options.json`). Un PDF ne s'ouvre qu'avec le compte d'un étudiant accepté dans la classe, à partir de sa date (fuseau `TZ` du serveur). Avant, ni le fichier ni son titre ne sont envoyés à l'étudiant. Fichiers dans `notes_cours/<cours>/`, 20 Mo au plus |
| En-têtes | Content-Security-Policy, X-Frame-Options, X-Content-Type-Options, Referrer-Policy, HSTS en HTTPS ; `Cache-Control: no-store` sur l'API |
| Conteneur | Processus sans privilèges (utilisateur `examgen`), `no-new-privileges`, port ouvert sur `127.0.0.1` seulement par défaut |
| Téléversements | Figures limitées à 20 Mo et aux formats png, jpg, pdf, eps |

Les comptes sont dans `mes_examens/.examgen/auth.sqlite3` (permissions 600). Sauvegardez `mes_examens`
au complet.

## Mettre l'application en ligne (HTTPS)

Ne publiez jamais l'application sur Internet en HTTP : les mots de passe circuleraient en clair.

**Avec le Caddy fourni** (certificat Let's Encrypt automatique) :
1. Faites pointer un nom de domaine (ex. `examens.moncegep.ca`) vers le serveur ; ouvrez les ports 80 et 443.
2. Dans `.env` : `EXAMGEN_DOMAIN=examens.moncegep.ca`
3. Lancez :
   ```
   docker compose -f docker-compose.yml -f docker-compose.https.yml up -d
   ```
   L'application n'est alors joignable que par Caddy, en HTTPS.

**Derrière un autre proxy** (nginx, Traefik, celui du cégep) : laissez `EXAMGEN_BIND=127.0.0.1`
(ou un réseau Docker interne), transmettez `Host`, `X-Forwarded-For` et `X-Forwarded-Proto`, et mettez dans
`.env` :
```
EXAMGEN_SECURE_COOKIES=1
FORWARDED_ALLOW_IPS=<adresse IP du proxy>
```
Sans cela, toutes les requêtes semblent venir du proxy et les limites d'essais s'appliquent à tout le monde.

**Sur un réseau local seulement** : `EXAMGEN_BIND=0.0.0.0` rend l'application accessible aux autres
ordinateurs à `http://<adresse-du-serveur>:8765`. C'est acceptable sur un réseau de confiance ; sinon
utilisez HTTPS.

## Variables d'environnement

| Variable | Défaut | Rôle |
|---|---|---|
| `EXAMGEN_AUTH` | `1` | `0` désactive les comptes (usage local seulement) |
| `EXAMGEN_ADMIN_EMAIL`, `EXAMGEN_ADMIN_PASSWORD` | vide | Premier administrateur |
| `EXAMGEN_LIBRARY_MODE` | `per-user` | `shared` = une banque commune |
| `EXAMGEN_SECURE_COOKIES` | `auto` | `1` derrière un proxy HTTPS |
| `EXAMGEN_TRUSTED_ORIGINS` | vide | Origines supplémentaires permises (si le proxy réécrit `Host`) |
| `EXAMGEN_SESSION_IDLE_HOURS`, `EXAMGEN_SESSION_MAX_HOURS` | `24`, `168` | Durée des sessions |
| `EXAMGEN_SEED` | `/app/seed` | Banque de départ copiée pour chaque nouvel enseignant |
| `EXAMGEN_SANDBOX_URL` | `http://isolation:8770` (compose) | Service isolé des vidéos manim et des conversions LibreOffice ; vide = mode Vidéo et conversion en PDF indisponibles sur le serveur |
| `EXAMGEN_ISOLATION_CPUS` | `1` | Processeurs accordés au service `isolation` (pas plus que ceux du serveur, sinon Docker refuse de le démarrer) |
| `EXAMGEN_SANDBOX_LOCAL` | vide | `1` permet quand même ces traitements dans le conteneur de l'application (déconseillé : tout enseignant approuvé pourrait lire les données des autres) |
| `EXAMGEN_AUTH_DB` | `$EXAM_APP_HOME/.examgen/auth.sqlite3` | Base des comptes |

## Limites connues

- Pas de courriel : l'administrateur voit les demandes dans l'application (badge dans le menu) et transmet
  lui-même les mots de passe temporaires.
- Les limites d'essais sont en mémoire : elles repartent à zéro au redémarrage du conteneur.
- Une seule instance du serveur (un seul processus) est prévue.
- Tout utilisateur approuvé voit le nom et le courriel des autres utilisateurs approuvés (liste de partage).
- Les traitements de plusieurs enseignants partagent le même conteneur isolé : une scène ou un document malveillant
  ne peut rien lire des banques, mais pourrait gêner un rendu ou une conversion lancé au même moment.
