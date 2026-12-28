# Correction assistée par une IA locale

La correction assistée lit les copies d'examen et les rapports de laboratoire avec un modèle d'IA qui tourne
**sur votre ordinateur** (avec [Ollama](https://ollama.com)). Rien n'est envoyé sur Internet. La fonction est
**désactivée** tant qu'aucune adresse de serveur Ollama n'est entrée dans **Paramètres** : les collègues qui ne
l'utilisent pas ne la voient pas.

## Ce que fait l'IA, et ce qu'elle ne fait pas

| Étape | Qui s'en charge |
|---|---|
| Lire la copie : nom, version, réponse finale de chaque partie (valeur, unité, lettre) | Modèle de vision (`qwen3.5:9b` par défaut), qui regarde **l'image de chaque page**, même d'un PDF tapé (son texte l'accompagne) : réponses écrites à la main ou au stylet par-dessus l'énoncé, lettres encerclées, schémas et graphiques ne sont pas manqués |
| Comparer la réponse à la clé **de la version de l'étudiant** | L'application, par calcul (tolérance de 2 % par défaut). L'IA ne voit jamais les bonnes réponses : elle ne peut pas « être d'accord » avec la clé |
| Repérer les étapes de la démarche faites correctement (points partiels quand la réponse finale est fausse) | Le même modèle, pendant la lecture de la page ; il voit les étapes décrites dans le barème, jamais les valeurs attendues. Vous cochez ou décochez chaque étape |
| Signaler ce qui est douteux | L'application : lecture peu certaine, réponse non trouvée, unité différente, facteur 10³ (préfixe oublié), signe |
| Points et commentaires d'un rapport de laboratoire, selon la grille | Modèle texte (`qwen3.5:9b` par défaut), qui propose ; vous décidez. Les graphiques, figures et tableaux en image d'un rapport tapé sont d'abord décrits par le modèle de vision, et les graphiques d'un Excel sont lus avec leurs données (axes, séries, courbe de tendance) |
| Note finale | **Vous** : chaque copie est confirmée à la main |

## Points partiels selon la démarche

Une **réponse finale juste** (valeur dans la tolérance) donne **tous les points** de la partie. Une réponse fausse ou
absente donne les points des **étapes de la démarche** que l'IA a vues faites correctement sur la copie, sans
dépasser les points de la partie.

- **Les étapes viennent du barème.** Dans la banque de questions (carte **Barème** de l'éditeur, lien **Démarche**
  sous chaque partie) ou dans un barème saisi (lien **Démarche** sous chaque partie) : une ligne par étape, avec ses
  points. Exemple pour une partie de 5 points : « Bonne équation de Doppler (source qui s'approche) » 2 pts,
  « Bonnes vitesses et bons signes » 1,5 pt ; le dernier 1,5 pt va à la réponse finale juste.
- Les critères d'un barème de la banque écrits comme « 2 pts schéma, 3 pts équation » servent aussi d'étapes.
- **Sans étapes, une démarche par défaut s'applique** à chaque partie numérique d'un point ou plus : 40 % pour les
  données initiales, les bonnes équations ou un schéma cohérent (une compréhension adéquate du problème), 40 % pour
  la démarche et l'utilisation correcte des équations (arrondis au demi-point inférieur). Les 20 % restants vont à
  la réponse finale juste et à son interprétation.
- **À la révision**, sous chaque partie fausse, les étapes s'affichent avec la certitude de l'IA : un clic coche ou
  décoche une étape et la note se recalcule. Une étape jugée avec peu de certitude met la partie en orange (à vérifier).
  Vous pouvez toujours taper directement les points de la partie.
- Changer les étapes du barème après la lecture recalcule les copies sans nouvel appel à l'IA ; les étapes nouvelles
  comptent comme « non vues » tant que la copie n'est pas relue (**Relire avec l'IA**) ou cochée à la main.

## Quel ordinateur faut-il ?

L'IA tourne sur **l'ordinateur où Ollama est installé**. Ce n'est pas forcément celui où vous utilisez CourseGen : un
portable de l'école peut utiliser l'IA d'un PC plus puissant du même réseau (voir plus bas).

Ce qui compte surtout, c'est la **mémoire de la carte graphique** (VRAM) : un modèle qui y tient en entier est 5 à 20 fois
plus rapide qu'un modèle qui déborde sur la mémoire ordinaire.

Depuis Qwen 3.5, **un seul modèle lit les images et le texte** : le même nom dans les champs « Modèle de vision » et
« Modèle texte » de Paramètres. La carte graphique n'a alors jamais à échanger de modèle entre une copie numérisée et un
commentaire, et un seul téléchargement suffit. Le menu **Configuration conseillée** de Paramètres remplit les deux champs.

| Modèle (Ollama) | Rôle | Téléchargement | VRAM conseillée |
|---|---|---|---|
| `qwen3.5:4b` | vision et texte, léger | ≈ 3,3 Go | 6 Go et plus |
| `qwen3.5:9b` | vision et texte (**par défaut**) | ≈ 6,6 Go | 8 Go et plus |
| `qwen3.6:27b` | vision et texte, le plus précis | ≈ 17 Go | 24 Go |
| `qwen2.5vl:7b` + `qwen2.5:14b` | anciens réglages (avant cette version), toujours pris en charge | ≈ 6 + 9 Go | 12 Go et plus |

| Niveau | Matériel | Modèle à choisir | Ce qu'on peut attendre* |
|---|---|---|---|
| **Pas recommandé** | Portable sans carte graphique (ex. i5 10ᵉ génération, 8 Go de RAM) | — | Plusieurs minutes par page : utilisez plutôt l'IA d'un autre PC du réseau |
| **Minimum** | Carte NVIDIA 6 Go (RTX 2060, 3050), 16 Go de RAM | `qwen3.5:4b` | 10 à 30 s par page ; vérifiez davantage les lectures d'écriture difficile |
| **Recommandé** | Carte NVIDIA 8 à 16 Go (RTX 3060, 3070, 4060, 4060 Ti, 4070), 16 à 32 Go de RAM | `qwen3.5:9b` | 5 à 15 s par page ; un groupe de 35 copies de 4 pages en 20 à 45 min |
| **Confortable** | Une carte 24 Go (3090, 4090), ou deux cartes (ex. 2 × RTX 3080 10 Go), 32 Go de RAM | `qwen3.6:27b` (une carte 24 Go) ou `qwen3.5:9b` (deux cartes) | quelques secondes par page ; meilleure lecture de l'écriture difficile |
| **Mac** | Puce Apple (M1 ou plus récente), 16 Go de mémoire minimum | 16 Go : `qwen3.5:4b` ; 24 Go : `qwen3.5:9b` ; 32 Go et plus : `qwen3.6:27b` | proche du niveau « Minimum » ou « Recommandé » selon la puce |

Les modèles Qwen 3 et plus récents savent « réfléchir » avant de répondre. CourseGen désactive ce mode : lire une
réponse finale ou écrire un fichier d'import n'y gagne presque rien, et la réflexion prendrait plusieurs minutes par page.
Les modèles Qwen 3.5 demandent une version récente d'Ollama : si `ollama pull` refuse le modèle, mettez Ollama à jour.

Vous aviez déjà configuré la correction ? Vos modèles ne changent pas tout seuls : Paramètres affiche un bouton
**Passer à qwen3.5:9b**, puis faites `ollama pull qwen3.5:9b` et, une fois satisfait, `ollama rm qwen2.5vl:7b qwen2.5:14b`
pour libérer l'espace.

\* Estimations, selon la taille des pages et la longueur des rapports. Prévoyez aussi **10 à 20 Go d'espace disque** libre
pour les modèles. Les cartes AMD Radeon récentes fonctionnent aussi avec Ollama (voir la liste sur ollama.com), mais
NVIDIA est le choix le plus simple.

## Installer Ollama

### Windows

1. Téléchargez **OllamaSetup.exe** sur <https://ollama.com/download> et installez-le (pas besoin d'être
   administrateur). Ollama démarre tout seul et reste dans la barre des tâches, près de l'horloge.
2. Ouvrez **PowerShell** (menu Démarrer → « PowerShell ») et téléchargez le modèle (il lit les copies et écrit les commentaires) :

   ```
   ollama pull qwen3.5:9b
   ```

3. Vérifiez : ouvrez <http://localhost:11434> dans un navigateur. La page doit afficher « Ollama is running ».

Pilote : une carte NVIDIA a besoin d'un pilote récent (GeForce Experience ou nvidia.com/drivers). `ollama ps`, pendant
une correction, indique si le modèle tourne sur la carte graphique (« 100% GPU ») ou en partie sur le processeur.

### macOS

1. Téléchargez Ollama sur <https://ollama.com/download>, glissez-le dans **Applications** et ouvrez-le une fois.
2. Dans **Terminal** : `ollama pull qwen3.5:9b` (ou `qwen3.5:4b` avec 16 Go de mémoire, `qwen3.6:27b` avec 32 Go et plus).
3. Vérifiez <http://localhost:11434>.

### Linux

```
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen3.5:9b
```

Ollama s'installe comme service (`systemctl status ollama`).

### Brancher CourseGen

Dans **Paramètres → Correction assistée (IA locale)**, entrez `http://localhost:11434`, cliquez **Tester** (la liste des
modèles installés apparaît), choisissez les modèles, puis **Enregistrer**. L'entrée **Correction assistée** apparaît dans
le menu, sous Évaluations. Si un modèle manque, l'écran de correction affiche la commande `ollama pull` à lancer.

### « Le modèle se répète sans fin » ou « token repeat limit reached »

Le modèle s'est mis à répéter le même mot et Ollama l'a arrêté. CourseGen relit la page jusqu'à deux fois avec d'autres
réglages. Si rien n'y fait, la page est signalée « non lue par l'IA » et le reste de la copie est corrigé normalement ;
la copie n'est en erreur que si aucune page n'a pu être lue. Si cela arrive souvent, mettez Ollama à jour ou choisissez
un autre modèle (`qwen3.5:9b` par défaut), puis cliquez **Relire avec l'IA**.

## Utiliser l'IA d'un autre ordinateur du réseau

Utile si vous corrigez sur un portable et que le PC avec la carte graphique est ailleurs dans la maison ou au bureau.
Sur le **PC qui a la carte graphique** :

- **Windows** : Paramètres → Système → Informations système → Paramètres système avancés → Variables d'environnement,
  ajoutez une variable utilisateur `OLLAMA_HOST` = `0.0.0.0`. Quittez Ollama (icône près de l'horloge → Quit) et relancez-le.
  Quand Windows demande l'accès réseau, autorisez les **réseaux privés** seulement.
- **macOS** : `launchctl setenv OLLAMA_HOST "0.0.0.0"`, puis quittez et rouvrez Ollama.
- **Linux** : `sudo systemctl edit ollama`, ajoutez
  ```
  [Service]
  Environment="OLLAMA_HOST=0.0.0.0"
  ```
  puis `sudo systemctl restart ollama`.

Trouvez son adresse (`ipconfig` sous Windows, ligne « Adresse IPv4 », par exemple `192.168.1.42`). Dans CourseGen, sur le
portable, entrez `http://192.168.1.42:11434` et cliquez **Tester**.

⚠️ Ollama n'a pas de mot de passe : ne l'ouvrez que sur un réseau de confiance (maison, réseau privé), jamais sur
Internet ni sur le Wi-Fi public du cégep.

## Application web (Docker)

Sur un serveur partagé, l'adresse n'est pas modifiable dans l'application (un enseignant ne doit pas pouvoir faire
appeler n'importe quelle adresse par le serveur). L'administrateur la définit avec une variable d'environnement, par
exemple dans `docker-compose.yml` :

```yaml
    environment:
      EXAMGEN_OLLAMA_URL: http://host.docker.internal:11434
    extra_hosts:
      - "host.docker.internal:host-gateway"
```

## Envoyer les copies avec un téléphone

Plutôt que de numériser, photographiez les copies : dans **Nouvelle correction**, cliquez **Photographier les copies avec
un téléphone**. Un code QR s'affiche (valide 30 minutes) ; scannez-le avec l'appareil photo du téléphone.

1. Le téléphone doit être sur le **même Wi-Fi** que l'ordinateur.
2. Sur le téléphone : tapez le nom de l'étudiant, **Photo** pour chaque page (le bouton devient « Page suivante »), puis
   **Envoyer la copie**. Les photos prises ainsi vont directement à l'ordinateur et ne sont pas gardées dans la galerie
   du téléphone. **Galerie** permet aussi d'envoyer des photos déjà prises.
3. Chaque copie arrive aussitôt sur l'ordinateur, en un PDF par étudiant. Quand tout est envoyé : **Lancer la lecture**.

Le code QR donne accès à une seule chose : ajouter des copies à cette correction, pendant 30 minutes. Dans l'application
de bureau, un petit serveur s'ouvre sur le réseau local (port 8766) qui ne sert que cette page ; Windows peut demander
d'autoriser l'accès réseau la première fois : choisissez **réseaux privés**. Conseils photo : feuille à plat, bien
éclairée, sans ombre, toute la page dans le cadre.

## Déposer le zip des travaux remis (Moodle, Omnivox)

Plutôt que de déposer les copies une à une, déposez directement le **zip téléchargé de la plateforme** : dans
Moodle, *Devoir → Télécharger tous les travaux remis* ; dans Omnivox (Léa), le téléchargement de toutes les copies
remises. CourseGen en tire **une copie par étudiant** et garde le nom inscrit sur la plateforme (l'IA ne le devine
pas). Les fichiers d'un même étudiant (rapport PDF + Excel) forment une seule copie, même si tout le monde a nommé
son fichier « rapport.pdf ». Un zip remis par l'étudiant est ouvert lui aussi. Les textes en ligne, les fichiers de
rétroaction et les types non pris en charge (Word, etc.) sont ignorés, et la liste s'affiche au lancement.
Zip de 600 Mo au plus.

### Travaux remis en équipe

Une copie peut appartenir à une équipe : le champ **Équipe** de la copie liste ses membres (séparés par « ; »), et
**chaque membre reçoit la note** dans le fichier de notes et dans Résultats. L'IA remplit ce champ quand elle lit
plusieurs noms sur la copie (page titre d'un rapport, par exemple) ; vérifiez-le avant de confirmer. Un devoir
Moodle « remis en groupe » arrive une seule fois, sous le nom du groupe (« Équipe 3 »). Videz le champ pour une
copie individuelle.

## Corriger un examen

1. L'examen doit avoir été **produit par l'application** (Générer un examen) : la clé de chaque version vient de la
   fiche `record.json` du dossier de l'examen.
2. Numérisez les copies : **un PDF par étudiant**, 150 à 200 ppp, nommé si possible `nom_prenom.pdf`. Des photos (PNG,
   JPG) fonctionnent aussi.
3. **Correction assistée → Nouvelle correction → Examen**, choisissez l'examen, déposez les fichiers, **Lancer la lecture**.
4. Pour chaque copie : les pages à gauche, ce qui a été lu à droite avec la clé de la version. Les lignes orangées sont à
   vérifier. Corrigez une valeur mal lue (la note se recalcule), changez la version si elle est mal lue, cochez ou
   décochez les étapes de la démarche d'une réponse fausse (points partiels), puis **Confirmer et suivante**.
5. **Notes (CSV)** : une ligne par étudiant, une colonne par question, prête pour Excel ou votre logiciel de notes.

Astuce : les réponses **encadrées** sont beaucoup mieux lues. Le pied de page « Version 2 » imprimé par l'application
permet de reconnaître la version sans erreur.

## Ajouter une copie plus tard

Un étudiant oublié, ou qui fait le même examen à une date ultérieure : ouvrez la correction et cliquez **Ajouter des
copies** (fichiers, zip ou téléphone). Cela fonctionne pour un examen, un examen avec un barème et un laboratoire, même
pendant que d'autres copies sont lues.

- Les nouvelles copies sont lues avec la même clé (ou la même grille) et portent la date de l'ajout. Les copies déjà
  corrigées, leurs points et leurs commentaires ne changent pas.
- Dans **Notes**, la copie confirmée remplace l'absence inscrite sous le même nom.
- Le zip de la plateforme téléchargé de nouveau contient tout le groupe : seuls les étudiants sans copie sont ajoutés, et
  les autres sont nommés. Pour ajouter quand même une nouvelle remise d'un étudiant déjà là, déposez son fichier seul.
- La copie d'une **reprise** générée par l'application peut aller dans la même correction : voir ci-dessous.

## Corriger une reprise

Une reprise a d'autres questions que l'examen régulier, donc son propre corrigé. Deux façons de faire :

- **Seule** : dans **Nouvelle correction → Examen produit**, choisissez l'examen suivi de « Reprise ». Toutes les copies
  sont corrigées avec le corrigé de la reprise.
- **Avec l'examen régulier** : ajoutez la copie à la correction de l'examen. Le mot « Reprise » imprimé sur la couverture
  et en bas des pages la fait reconnaître. Sinon, choisissez **Reprise** dans le champ **Version** de la copie, puis
  **Relire avec l'IA** pour qu'elle soit relue avec les questions de la reprise.

Dans **Notes**, les copies confirmées de la reprise vont dans l'évaluation « Examen 1 (reprise) », séparée de l'examen
régulier. Une reprise faite en dehors de l'application se corrige comme tout examen fait ailleurs, avec un barème.

## Corriger un examen qui n'a pas été produit par l'application

Un examen fait ailleurs (Word, LaTeX, papier) se corrige aussi : vous entrez le barème, puis vous déposez seulement
les copies.

1. **Correction assistée → Nouvelle correction → Examen avec un barème**, donnez un titre.
2. **Barème par défaut** : déposez le fichier de l'examen (PDF, Word, photos ou `.tex`), et son corrigé si vous
   l'avez, puis **Préparer le barème**. Chaque page est examinée en entier par le modèle de vision, avec son texte :
   questions, sous-questions, points imprimés, nombre de choix, et les **figures, graphiques et tableaux** dont chaque
   question a besoin (notés sous la question). Les points imprimés sont gardés ; sinon **20 points par question à
   développement et 20 points pour l'ensemble des choix multiples**, ramenés au total imprimé (« /100 ») s'il y en
   a un. Avec le corrigé, les valeurs attendues et les bonnes lettres sont remplies : ces parties sont corrigées
   automatiquement, avec la démarche par défaut. Sans IA, le barème est tiré de la numérotation du texte. Tout se
   modifie ensuite comme un barème entré à la main.
3. Pour chaque question : **Développement** (une partie par réponse : ce qui est demandé, la **valeur attendue** et
   son unité, les points) ou **Choix multiple** (nombre de choix, bonne lettre, points). Une partie sans nombre
   (explication, schéma) reçoit un **critère** : elle vous est présentée pour la corriger à la main. Sous chaque
   partie, **Démarche** liste les étapes qui donnent des points partiels (voir plus haut).
4. Déposez les copies (ou photographiez-les avec un téléphone), **Lancer la lecture**. L'IA ne voit jamais le
   barème : elle lit les réponses finales, l'application les compare aux valeurs attendues (tolérance des paramètres).
5. Le bouton **Barème** de la correction permet de le modifier après coup : toutes les copies sont recalculées sans
   nouvelle lecture, vos points ajustés à la main sont gardés.
6. Les copies confirmées arrivent dans **Notes** (une évaluation au titre de la correction) et sont incluses dans la
   sauvegarde des notes, comme les autres corrections.

## Corriger des rapports de laboratoire

Le laboratoire doit avoir une **grille d'évaluation** (écran Laboratoires). Chaque **travail à remettre** (variante
de l'encadré, p. ex. « Fichier Excel » ou « Rapport complet ») peut avoir sa propre grille et ses fichiers attendus ;
sinon il est corrigé avec la grille générale du labo. Choisissez le laboratoire *et* le travail à remettre : le modèle
reçoit la grille de ce travail, et une copie à qui il manque un fichier attendu (le PDF d'un rapport complet, par
exemple) est signalée dans l'écran de révision. Déposez les rapports en PDF ou en photos,
et les fichiers Excel (`.xlsx`) ou CSV de données. **Un PDF et un Excel du même nom forment une seule copie**
(`roy_camille.pdf` + `roy_camille.xlsx`). Un rapport numérisé est d'abord transcrit par le modèle de vision, puis le
modèle texte propose des points et un commentaire par critère. Dans un Excel, le modèle lit les cellules, mais aussi les zones de texte, les graphiques (séries, axes, droite de tendance avec sa pente et son R²) et les images (décrites par le modèle de vision, six par fichier au plus), chacun avec la feuille et la cellule où il se trouve. Les deux dernières corrections que vous avez confirmées
pour le même laboratoire, avec la même grille, lui sont données en exemple : ses propositions se rapprochent de votre façon de corriger dès
les premières copies.

### Note de l'IA : activée ou non

Le commutateur **Note de l'IA** (au dépôt de n'importe quelle correction, et en haut de l'écran de révision) décide si
les points sont donnés automatiquement. Désactivé, rien ne change dans la lecture : pour un examen, la réponse lue, la
clé (✓/✗) et les étapes de la démarche restent affichées ; pour un laboratoire, le modèle écrit toujours un
commentaire par critère. Mais chaque partie ou critère attend **votre** note (case pointillée, « — ») : vous notez
en vous fiant à ces indications, et l'en-tête compte ce qui reste à noter. Le
changement s'applique tout de suite aux copies déjà lues, sans nouvelle lecture ; réactivé, les points proposés
reviennent là où vous n'avez rien mis.

### Les commentaires sur la copie

Dans l'écran de révision, chaque commentaire (et, pour un examen, chaque partie corrigée) est **épinglé sur la copie**,
à l'endroit qu'il vise : une pastille numérotée sur la page, et le commentaire dans la marge, à la même hauteur. Le
modèle indique la page, un passage cité du rapport (retrouvé dans le texte du PDF) ou une cellule de l'Excel ; pour un
examen, la hauteur de la réponse lue. L'onglet du fichier **Excel ou CSV** montre le classeur tel qu'il a été remis :
ses feuilles, ses cellules, les formules (barre ƒx), et par-dessus les cellules, à leur place, ses graphiques (redessinés à partir de leurs données, courbe de tendance comprise), ses zones de texte et ses images (le bouton « objets » les cache), avec les cellules commentées
en surbrillance.

- Cliquez sur une pastille ou un commentaire de la marge pour modifier les points et le commentaire **sur la copie**.
- **Glissez** une pastille pour la déplacer (sur une autre page aussi), ou **Déplacer** puis cliquez sur la page ou la
  cellule visée. Un commentaire sans emplacement attend en haut de la copie (**Placer**).
- **Copie en grand** met la copie en pleine largeur avec la note et **Confirmer** dans sa barre ; **Côte à côte**
  revient à la copie à gauche et la correction à droite.
- **Ajouter** épingle un commentaire que vous tapez, sur une page ou une cellule.

Pour un examen, le modèle de vision écrit aussi un commentaire pour chaque partie qui a perdu des points, une fois la
copie notée (une question de plus au modèle par page concernée). Il reçoit alors la réponse attendue, avec la consigne
de ne pas la donner à l'étudiant ; il ne change aucun point. Si vous corrigez la réponse lue, son commentaire disparaît :
**Commentaires de l'IA**, au bas de la copie, en redemande. Vos propres commentaires sont toujours gardés.

### Écrire sur la copie (stylet, doigt, souris)

**Stylo** ouvre les outils : stylo, surligneur, gomme (elle enlève un trait entier), commentaire tapé, couleurs,
épaisseurs, annuler et rétablir. Sur un téléphone ou une tablette, la copie prend tout l'écran.

- Sans stylet, un doigt dessine et deux doigts font défiler et agrandissent. Dès qu'un stylet touche l'écran, le doigt
  fait défiler et la main posée ne laisse pas de trace ; le bouton en forme de main change ce choix.
- Chaque trait est enregistré aussitôt (`.correction/jobs/<id>/ink/`, compris dans la sauvegarde). Sans réseau, un
  avertissement s'affiche et les traits sont renvoyés dès que possible : gardez la page ouverte.
- Pour corriger sur un téléphone ou une tablette, ouvrez l'application web dans son navigateur. L'application de bureau
  n'est accessible que sur son ordinateur, écran tactile compris.

### Commentaires audio

**Commentaire audio**, sous un commentaire (question, critère, commentaire ajouté sur la copie, commentaire général),
enregistre votre voix. Une barre au bas de l'écran montre le temps : **Pause**, **Terminer** ou **Annuler**. Vous pouvez
défiler, écrire sur la copie ou passer à une autre pendant que vous parlez : l'enregistrement va au commentaire où il a
commencé. Un enregistrement par commentaire, de 10 minutes au plus (environ 360 Ko par minute).

- Pour parler d'un endroit précis : **Ajouter**, touchez la page, puis **Commentaire audio**. Le texte est facultatif.
- Le navigateur demande l'accès au micro la première fois. Il ne l'accorde qu'à une page en **https** ou ouverte sur
  l'ordinateur même (`localhost`). Ailleurs, l'icône de fichier à côté prend un son enregistré autrement, par exemple une
  note vocale du téléphone.
- Les sons sont dans `.correction/jobs/<id>/audio/`, compris dans la sauvegarde. Rien n'est envoyé à l'IA.

### Remettre les copies corrigées

**Copie corrigée (PDF)** donne une copie : un sommaire (note, points et commentaire par question, commentaire général),
puis les pages avec vos traits et les commentaires dans la marge. **Copies corrigées**, en haut, donne tout le groupe
dans un ZIP, avec les notes en CSV ; une copie non confirmée porte la mention « Correction provisoire ». La clé n'est pas
dans ces PDF. Les commentaires sur un fichier Excel sont listés au sommaire avec leur cellule.

Avec des commentaires audio, le bouton devient **Copie corrigée (PDF et audio)** : un ZIP avec le PDF et un MP3 par
commentaire (`…_audio_Q2a.mp3`, `…_audio_C1.mp3`), nommé dans le PDF à l'endroit visé. Les sons sont aussi joints au PDF :
Acrobat, Firefox et d'autres lecteurs les montrent dans leurs pièces jointes, mais pas tous ; remettez aussi les MP3.

Si vos étudiants ont un compte ([Comptes étudiants](securite.md#comptes-étudiants)), publier les notes **avec la copie
corrigée** suffit : chacun écoute les commentaires de sa propre copie dans son espace, sous sa note.

## Vie privée (Loi 25)

- Les copies, les images des pages et les notes sont dans le dossier `.correction/` de votre bibliothèque, sur votre
  ordinateur. Ce dossier est exclu de Git (`.gitignore`) : rien ne part sur GitHub.
- **Supprimer** une correction efface ses copies et ses images.
- Les copies **confirmées** sont gardées dans `.correction/training/` comme exemples d'entraînement (voir plus bas).
  Elles contiennent le travail d'étudiants : gardez ce dossier sur votre poste et effacez-le quand vous n'en avez plus
  besoin.

## Plus tard : ajuster les modèles à votre correction (LoRA)

Chaque copie confirmée ajoute une ligne dans `.correction/training/` :

- `exam_reads.jsonl` : les pages, ce que le modèle a lu et ce que **vous** avez validé (le champ `changed` liste les
  lectures que vous avez dû corriger, les exemples les plus utiles) ;
- `lab_feedback.jsonl` : la grille, le rapport, ce que le modèle a proposé et vos points et commentaires finaux.

**Quand est-ce que ça vaut la peine ?** Quand vous corrigez souvent les mêmes erreurs de lecture (écriture d'un groupe,
notation particulière) et que vous avez au moins 200 à 300 copies confirmées. Avant ça, le gain est faible : les
exemples donnés au modèle et la vérification des lignes orangées suffisent.

### 1. Préparer les données

```
python tools/correction_dataset.py ~/exam_app/.correction/training dataset/ --only-changed
```

Produit `dataset/vision.jsonl` (une page et sa lecture validée par ligne) et `dataset/labs.jsonl` (un rapport et votre
correction par ligne), au format conversationnel lu par Unsloth, LLaMA-Factory et TRL.

### 2. Entraîner (une RTX 3080 suffit)

Le plus simple est [Unsloth](https://docs.unsloth.ai) : il entraîne en QLoRA (modèle chargé en 4 bits, seuls de petits
adaptateurs sont appris), ce qui fait tenir un modèle de vision de 7 milliards de paramètres dans 10 Go.

```
python -m venv lora && lora\Scripts\activate        # Windows ; source lora/bin/activate sous Linux
pip install unsloth
```

Les étapes du script (voir l'exemple « Qwen2.5-VL vision fine-tuning » de la documentation d'Unsloth) :

1. charger `unsloth/Qwen2.5-VL-7B-Instruct-bnb-4bit` avec `FastVisionModel.from_pretrained(..., load_in_4bit=True)` ;
2. ajouter les adaptateurs LoRA (`r=16`, `lora_alpha=16`) sur les couches de langage, et seulement si les erreurs
   viennent de la lecture de l'image, sur les couches de vision ;
3. charger `vision.jsonl` (chaque ligne a ses `messages` et le chemin de son image) ;
4. entraîner 1 à 3 époques, taux d'apprentissage 2e-4, lot de 2 avec accumulation de 4 : compter environ 1 h pour
   500 pages sur une 3080 ;
5. exporter en GGUF : `model.save_pretrained_gguf("qwen-vl-correction", tokenizer, quantization_method="q4_k_m")`.

L'export des modèles **de vision** vers Ollama évolue vite (il faut le modèle et son encodeur d'images) : suivez la
page « Saving to Ollama » de la documentation d'Unsloth pour la version que vous installez, et testez le modèle avec
`ollama run` sur une page avant de l'utiliser pour corriger.

Gardez 10 % des copies hors de l'entraînement pour vérifier que le modèle ajusté lit **mieux** que l'original sur des
copies qu'il n'a jamais vues.

Pour les rapports de laboratoire, entraînez plutôt `Qwen2.5-7B-Instruct` sur `labs.jsonl` : le 14B ne tient pas en
QLoRA dans 10 Go. Avec deux cartes, la deuxième peut lire des copies pendant que la première entraîne.

### 3. Utiliser le modèle ajusté

Créez un fichier `Modelfile` à côté du `.gguf` :

```
FROM ./qwen-vl-correction-Q4_K_M.gguf
```

puis `ollama create correction-vision -f Modelfile`, et choisissez `correction-vision` comme **Modèle de vision**
dans Paramètres. Pour revenir en arrière, remettez le modèle d'avant (ex. `qwen3.5:9b`).
