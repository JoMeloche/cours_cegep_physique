<p align="center">
  <img src="docs/assets/banner.svg" alt="CourseGen : examens, échéancier, laboratoires et quiz Moodle pour un cours de cégep" width="100%">
</p>

<p align="center">
  <a href="https://github.com/JoMeloche/cours_cegep_physique/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/JoMeloche/cours_cegep_physique/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://github.com/JoMeloche/cours_cegep_physique/releases/latest"><img alt="Dernière version" src="https://img.shields.io/github/v/release/JoMeloche/cours_cegep_physique?include_prereleases&label=version&color=4f46e5"></a>
  <a href="LICENSE"><img alt="Licence MIT" src="https://img.shields.io/badge/licence-MIT-22c55e"></a>
  <img alt="Docker" src="https://img.shields.io/badge/docker-compose-2496ED?logo=docker&logoColor=white">
  <img alt="Windows, macOS, Linux" src="https://img.shields.io/badge/desktop-Windows%20%C2%B7%20macOS%20%C2%B7%20Linux-6b7280">
  <img alt="Moodle 5.1" src="https://img.shields.io/badge/Moodle-5.1-F98012?logo=moodle&logoColor=white">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white">
  <img alt="React" src="https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black">
  <img alt="LaTeX" src="https://img.shields.io/badge/LaTeX-pdflatex-008080?logo=latex&logoColor=white">
</p>

<p align="center">
  <b>Français</b> · <a href="#english">English</a>
  &nbsp;|&nbsp;
  <a href="#-installation">Installation</a> ·
  <a href="#-tout-le-cours-au-même-endroit">Fonctionnalités</a> ·
  <a href="#-ajouter-des-questions">Questions</a> ·
  <a href="CONTRIBUTING.md">Contribuer</a> ·
  <a href="CHANGELOG.md">Nouveautés</a>
</p>

**CourseGen** prépare toute la session d'un cours de cégep à partir de vos fichiers LaTeX. Les **examens**, l'**échéancier** daté jour par jour, les **laboratoires** et les **quiz** viennent de la même banque et restent liés : déplacez une séance, et la date de remise du labo, la fermeture du quiz et la date de l'examen suivent. Un clic produit ensuite le cours complet pour **Moodle**.

La version 1 ne faisait que les examens. Elle les fait toujours : vous choisissez le cours, le numéro d'examen, la date et la durée ; l'application choisit les questions, tire de nouvelles valeurs pour chaque version, calcule les solutions et produit un PDF d'examen et un PDF de solutionnaire par version, par exemple `203-NYC-05_Examen_1_A26_v1.pdf`.

> [!NOTE]
> Seul le nom du projet change : les installateurs, l'application, la commande `examgen` et l'image Docker gardent
> leur nom actuel (`ExamGen-Setup.exe`, `ExamGen.app`, `ghcr.io/jomeloche/exam_cegep_physique`), et les commandes
> d'installation et de mise à jour ci-dessous restent les mêmes.

> [!TIP]
> **Nouveau dans la version 3.0** : un menu en cinq sections avec *Créer du matériel* (Examen, Quiz, Labo, Devoir,
> Simulation, Exercices), des **simulations** interactives ou en vidéo manim écrites par une IA locale, des
> **devoirs** et des **exercices supplémentaires** tirés de la banque, **trois banques de questions** (intégrée,
> la mienne, celle des collègues), l'**import de documents** .pdf/.docx avec une IA, un **échéancier** où les labos
> vont seulement en local de labo et dont la durée est vérifiée, un **thème de couleur** par enseignant avec le logo
> du cégep, et l'**app de bureau synchronisée** avec le serveur du cégep. Détails : [Nouveautés](#-nouveautés-de-la-version-30)
> et [CHANGELOG.md](CHANGELOG.md).

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/home-dark.png">
    <img src="docs/assets/home.png" alt="Écran Mes cours : les étapes d'une session et une carte par cours avec son échéancier, ses labos, ses quiz, ses examens et sa banque de questions" width="100%">
  </picture>
</p>

## 🧭 Tout le cours au même endroit

L'application s'ouvre sur **Mes cours** : les étapes d'une session et une carte par cours qui mène à son échéancier, son plan de cours, ses labos, ses quiz, ses examens et sa banque de questions. Le menu suit la session :

| Menu | Onglets | Ce qu'il fait |
|---|---|---|
| **Mes cours** | | Les étapes d'une session et l'état de chaque cours |
| **Planifier** | Échéancier · Plan de cours | Calendrier, horaire de chaque groupe, séances datées (labos en local de labo), PDF, agenda, Moodle ; compétence, évaluations, politiques |
| **Créer du matériel** | Examen · Quiz · Labo · Devoir · Simulation · Exercices | Examens en versions, quiz Moodle, labos LaTeX, devoirs et exercices sans espace de réponse, simulations interactives et vidéos manim |
| **Évaluer** | Documents produits · Correction assistée · Notes · Statistiques | Tous les PDF et **Refaire**, correction avec une IA locale, notes et export Omnivox |
| **Banque de questions** | Questions · Nouvelle question · Importer | Banque intégrée, ma banque, banque des collègues ; éditeur LaTeX ; import de .pdf/.docx avec une IA, ou d'une banque de questions Moodle |
| **Paramètres** | | Apparence, identité du cégep, serveur du cégep (app de bureau), cours, page couverture |

### 📝 Examens

| | |
|---|---|
| 🎲 **Versions automatiques** | Chaque version reçoit de nouvelles valeurs tirées dans l'intervalle de chaque variable, ou des questions différentes. Les choix de réponse sont mélangés. |
| 🧮 **Solutions calculées** | Solutions étape par étape calculées avec SymPy, réponses seulement, ou solutionnaire rédigé en LaTeX. |
| ✍️ **Questions en LaTeX** | Éditeur avec coloration, variables `\v{m}`, images, et bouton **Tester** qui compile la question avec 5 jeux de valeurs avant l'enregistrement. |
| 📐 **Figures TikZ** | Plus de 100 questions et 40 solutions ont des dessins TikZ (plans inclinés, poulies, circuits, tracés de rayons…) dont les angles et les valeurs suivent les variables de chaque version. |
| 🗓️ **Autant d'examens que voulu** | Examens 1, 2, 3, 4… et un **examen final** qui pige dans tous les thèmes du cours. Chaque examen peut avoir son titre sur la copie (« Examen de mi-session »). |
| 🏷️ **Code du cours imprimé** | Un cours rangé dans le dossier `203-SN3-RE` peut s'imprimer `203-NYC-05` sur l'en-tête et dans le nom des fichiers. |
| ⏱️ **Durée respectée** | Le temps estimé de chaque question guide le choix pour remplir la durée sans la dépasser. |
| 📚 **Banque de départ** | 1409 questions de physique : 203-SN1-RE, 203-SN2-RE, 203-SN3-RE, MAN-SEC4 et MAN-SEC5, à modifier, compléter ou remplacer. |
| 👩‍🏫 **Plusieurs professeurs par examen** | Un examen commun à plusieurs enseignants : choisissez-les dans **Générer un examen** (mémorisés par cours) ; la page couverture imprime « Professeurs : A, B et C » et **Examens produits** affiche tous les noms. Le libellé au pluriel se règle dans **Paramètres › Page couverture**. |
| 🔢 **Numéro de tirage** | Le numéro qui décide des questions et des valeurs est affiché en gros et s'explique simplement : même numéro, même examen. Il est imprimé sur le solutionnaire ; **Refaire** (Examens produits) rouvre un examen avec son numéro et tous ses réglages. |
| 🔑 **Clé de correction** | Une page avec les réponses finales (unités, chiffres significatifs) et les lettres des choix de réponse, toutes les versions côte à côte. |
| 🧾 **Barème par partie** | Points par sous-question (a, b, c…) avec critères de correction, imprimés sous la question, dans le solutionnaire et la clé. |
| 🔁 **Examen de reprise** | Une version qui n'utilise aucune question de l'examen régulier de la session (`…_reprise.pdf`). Choisissez les élèves qui la font : les questions que chacun a déjà eues dans le cours sont aussi écartées. |
| 📄 **Aide-mémoire** | Feuille de formules LaTeX par cours ou par examen, à la fin de chaque copie ; aide-mémoires fournis pour SN1, SN2 et SN3 (`formulas/`). |
| 🖨️ **Prêt à imprimer** | Pied de page sur chaque page (cours, examen, version, « Page 3 de 7 ») et un seul PDF d'impression avec les versions en alternance ; en recto verso, chaque copie commence sur une nouvelle feuille. |
| 📝 **Version Word** | Chaque PDF (examen, solutionnaire, clé, devoir, labo, échéancier, plan de cours) existe aussi en `.docx` à modifier, avec des équations Word natives ; les schémas deviennent des images. |
| ♿ **Copies adaptées** | Même version avec temps supplémentaire, texte plus gros, police sans empattement, interligne ou une question par page. |
| 🎯 **Compétences** | Chaque thème se relie aux éléments de la compétence ; l'écran montre la part de l'examen qui porte sur chaque élément et signale un élément absent du final. |

<p align="center"><img src="docs/assets/generate.png" alt="Créer du matériel › Examen : deux professeurs, numéro de tirage, versions et questions choisies avec leurs sous-thèmes et leurs valeurs" width="100%"></p>

### 📅 Échéancier

- **Calendrier de la session** : début et fin, congés, journées qui suivent l'horaire d'un autre jour (« le vendredi  2 octobre suit l'horaire du lundi »), période des examens finaux. Exemple fourni : Automne 2026 (`calendars/A26.yaml`).
- **Horaire de la semaine** : jours, durée, théorie ou labo, local.
- **Séances dans l'ordre** : notions, activité, « À remettre », examen, labo ou quiz lié. Chaque séance reçoit sa date ; l'aperçu se met à jour à chaque modification et signale les séances de trop et les périodes libres.
- **Sorties** : échéancier en PDF. Une séance d'examen ouvre l'écran **Générer un examen** avec le cours, le numéro et la date déjà remplis.
- **Importer un agenda (`.ics`)** : un calendrier exporté de Google Agenda, Outlook, Apple Calendrier ou CourseGen
  devient un échéancier, sans IA : horaire de la semaine, séances, examens, remises et dates, avec un aperçu avant la création.
- **Agenda (`.ics`)** : le bouton **Agenda** donne un fichier par groupe, en version étudiants et en version enseignant.
  Avec une heure de début pour chaque période, les cours deviennent des événements à l'heure du Québec avec le local ;
  sinon, des événements d'une journée. Chaque événement liste les notions, l'activité, le travail à remettre, la note et, pour un examen, la matière couverte ; remises et fermetures de quiz ont leurs propres événements. S'importe dans Google Agenda, Apple Calendrier, Outlook et Moodle ; réimporter un fichier modifié met à jour les mêmes événements.
- **Diapositives de chaque cours** : téléversez le PowerPoint d'une séance (.pptx, .odp, .key…), l'application en fait un PDF avec LibreOffice (ou téléversez le PDF). Les versions enseignant (application, agenda, PDF enseignant) pointent vers le PowerPoint ; les étudiants (PDF de l'échéancier, agenda étudiants, cours Moodle) ne reçoivent que le PDF, par un lien public signé. Sur un serveur, `EXAMGEN_PUBLIC_URL` donne l'adresse utilisée par les étudiants.
- **Notes de cours pour les étudiants** (application web, option qu'un administrateur active dans *Utilisateurs*) : ajoutez des PDF à une séance ; les étudiants acceptés les ouvrent dans leur espace à partir de la date choisie, calculée selon l'horaire de leur groupe.
- **Dupliquer** un échéancier pour une autre session ou un autre groupe.
- **Plusieurs groupes par cours** : un même échéancier sert à tous les groupes (ex. 3 groupes de SN1). Séances, notions, labos, examens et quiz sont communs ; chaque groupe a son horaire de la semaine, ses locaux, ses jours sans cours et donc ses dates. Un sélecteur de groupe montre l'échéancier, le PDF, les remises de labo et le `.ics` de chaque groupe ; les quiz et le cours Moodle reçoivent les dates de chaque groupe (dérogations de groupe dans Moodle).
- **Dossier du cours** : créer un échéancier crée `Enseignant/Session/Cours/` (ex. `Jo/A26/203-SN3-RE/`) dans les
  examens produits, avec les sous-dossiers `Examens`, `Echeancier`, `Laboratoires`, `Quiz` et `Moodle`, partagé par tous les groupes. Les examens du cours s'y enregistrent.

<table>
  <tr>
    <td width="62%"><img src="docs/assets/echeancier.png" alt="Écran Échéancier : séances à gauche, aperçu daté de l'échéancier à droite"><p align="center"><sub>Écran Échéancier : séances et aperçu daté</sub></p></td>
    <td width="38%"><img src="docs/assets/echeancier-pdf.png" alt="Échéancier en PDF : dates, séances, notions, laboratoires et locaux"><p align="center"><sub>L'échéancier en PDF</sub></p></td>
  </tr>
</table>

### 📘 Plan de cours

Programme, pondération, enseignants et disponibilités, présentation, compétence et ses éléments, évaluations et pondérations (proposées d'après l'échéancier), calendrier par semaine, matériel et politiques. Le PDF prend ses dates dans l'échéancier choisi : ajoutez une séance et le calendrier du plan de cours suit (`plans_de_cours/<cours>.yaml`).

**Un modèle par cégep** (Plan de cours → *Gérer les modèles*) : logo et sa position, nom du cégep et du département, couleur, bloc titre (centré, à gauche ou en bandeau), en-tête et pied de page avec champs (`{cours}`, `{session}`,
`{page}`…), ordre des sections, textes obligatoires du cégep (PIEA, politique linguistique…), blocs et préambule LaTeX.
Chaque cours choisit son modèle, ou prend celui par défaut. Un modèle s'exporte en un fichier JSON, logo compris, que les collègues du même cégep importent en un clic (`plans_de_cours/modeles/<modèle>.yaml`).

<p align="center"><img src="docs/assets/plan-de-cours-pdf.png" alt="Plan de cours en PDF : enseignant et calendrier de la session semaine par semaine" width="60%"></p>

### 🧪 Laboratoires

Une banque de laboratoires en LaTeX, comme les questions (`labs/<cours>/<nom>.yaml` + `.tex`), avec éditeur et aperçu PDF.
L'en-tête imprime le cours en haut à gauche, la session (**A26**) en haut à droite et « Laboratoire 8 : Transferts de chaleur » au centre. L'encadré **Travail à remettre** existe en plusieurs variantes par labo (fichier Excel, rapport complet…) : chaque échéancier choisit la sienne ou écrit un texte propre à la session. Liée à une séance, le labo reçoit son numéro et sa date de remise (par défaut, la période de labo suivante). PDF d'un labo ou ZIP de tous les labos de la session. Une **grille d'évaluation** (critères et points) s'imprime avec le labo et note le devoir Moodle. Format : [docs/lab_format.md](docs/lab_format.md).

<table>
  <tr>
    <td width="60%"><img src="docs/assets/labs.png" alt="Créer du matériel › Labo : banque de labos et éditeur LaTeX"><p align="center"><sub>Banque de laboratoires</sub></p></td>
    <td width="40%"><img src="docs/assets/lab-pdf.png" alt="Laboratoire 8 en PDF avec le cours en haut à gauche et A26 en haut à droite"><p align="center"><sub>Le labo imprimé, en-tête A26</sub></p></td>
  </tr>
</table>

### ✅ Quiz et Moodle

- **Quiz** faits de questions de la banque, attachés à une séance : ouverture le jour du cours précédent, fermeture à 23 h 59 la veille. Un clic crée un quiz « Préparation au cours de … » pour chaque séance de théorie, d'après ses notions.
- **Export XML Moodle** : questions conceptuelles en choix multiple avec l'explication en rétroaction, questions de développement en questions **calculées** dont les valeurs changent d'un étudiant à l'autre, LaTeX rendu par MathJax, images et dessins TikZ inclus. Les questions de la banque s'importent et se corrigent dans Moodle 5.1.
- **Cours Moodle complet (`.mbz`)** : le bouton **Moodle** de l'échéancier crée une sauvegarde à restaurer dans Moodle : une section par semaine avec ses séances et un encadré « À faire », l'échéancier en PDF et l'agenda `.ics` des étudiants, les quiz avec leurs dates, chaque labo en PDF avec un devoir « Travail à remettre », un devoir par remise et les examens dans le calendrier du cours. Détails : [docs/moodle_course.md](docs/moodle_course.md).

<table>
  <tr>
    <td width="60%"><img src="docs/assets/quiz.png" alt="Créer du matériel › Quiz : quiz de préparation liés aux séances, dates d'ouverture et de fermeture"><p align="center"><sub>Quiz de préparation liés aux séances</sub></p></td>
    <td width="40%"><img src="docs/assets/moodle.png" alt="Fenêtre Cours Moodle (.mbz) : organisation des sections, devoirs, calendrier .ics"><p align="center"><sub>Export du cours complet pour Moodle</sub></p></td>
  </tr>
</table>

### 🤖 Correction assistée (optionnelle, IA locale)

- **Copies d'examen** : déposez les PDF numérisés ou les photos ; un modèle de vision qui tourne sur votre ordinateur  ([Ollama](https://ollama.com)) lit le nom, la version et chaque réponse finale. L'application compare la réponse à la  clé **de la version de l'étudiant** (tolérance réglable) et signale les lectures douteuses, les unités et les préfixes oubliés. L'IA ne voit jamais les bonnes réponses ; vous confirmez chaque copie et exportez les notes en CSV.
- **Rapports de laboratoire** : PDF, photos et fichiers Excel ; points et commentaires proposés pour chaque critère de la grille d'évaluation, à ajuster.
- **Depuis un téléphone** : un code QR ouvre l'appareil photo du téléphone ; chaque copie photographiée arrive dans
  l'application en un PDF, sans passer par la galerie.
- **Ordinateur** : une carte NVIDIA de 6 Go minimum, 8 à 16 Go recommandés (ou un Mac à puce Apple de 16 Go et plus). Un seul modèle, `qwen3.5:9b` par défaut, lit les copies et écrit les commentaires, les imports et les simulations ; `qwen3.5:4b` pour une petite carte, `qwen3.6:27b` pour une carte de 24 Go. Un portable sans carte graphique peut utiliser l'IA d'un autre PC du réseau. Installation pas à pas (Windows, macOS, Linux) et tableau des configurations : [docs/correction_ia.md](docs/correction_ia.md#quel-ordinateur-faut-il-).
- Désactivée tant qu'aucun serveur Ollama n'est entré dans Paramètres. Les copies restent dans `.correction/`, hors de  Git ; les copies confirmées servent d'exemples pour ajuster les modèles plus tard (LoRA). Détails : [docs/correction_ia.md](docs/correction_ia.md).

<p align="center"><img src="docs/assets/correction.png" alt="Correction assistée : pages numérisées, réponses lues, clé de la version et points" width="90%"></p>

### 📊 Notes et statistiques

- **Saisie des notes** : pour chaque examen produit (et sa reprise) ou laboratoire, une grille par partie de question  ou par critère, avec le groupe, le professeur et la version de chaque étudiant. Collez le tableau depuis Excel ou un CSV ; les copies confirmées dans la Correction assistée s'ajoutent toutes seules et restent si la correction estsupprimée. **Exporter pour Omnivox** donne un CSV (No de DA, Nom, Prénom, Groupe, Note) à importer dans Léa.
- **Statistiques** : moyenne, médiane, écart type et taux de réussite par professeur, session, cours, groupe et évaluation ; répartition des notes ; évolution d'une session à l'autre ; écart entre les versions d'un examen ; fidélité (α de Cronbach) ; réussite et discrimination de chaque question de la banque et de chacune de ses parties ; réussite par thème et par critère de laboratoire ; étudiants dont la moyenne est sous le seuil. Filtres combinables.
- Les notes restent dans `.resultats/`, hors de Git. *Paramètres → Sauvegarde des notes et corrections* en fait une copie (.zip à télécharger, ou sauvegardes automatiques dans un dossier au choix) et la restaure.

<p align="center"><img src="docs/assets/statistiques.png" alt="Statistiques : moyennes, répartition des notes, comparaison par professeur et évolution par session" width="90%"></p>

### 👥 Partage et comptes

- **Cours complets** : exportez tout un cours dans un fichier `.cours` (échéancier, calendrier, structures d'examen, questions, figures, labos et quiz) et importez-le dans l'application d'un collègue. Une importation n'écrase rien : fichier identique ignoré, question différente ajoutée sous un autre nom.
- **Version web multi-utilisateur** : n'importe qui peut demander un compte en expliquant pourquoi, un administrateur  approuve. Chaque enseignant a sa banque et partage des questions, des labos ou un cours entier avec tous ou avec des collègues choisis, qui le retrouvent dans « Cours partagés avec moi » et le copient pour l'adapter.
- **Comptes étudiants** (version web) : l'étudiant s'inscrit avec son nom, son numéro d'admission et son enseignant, qui l'accepte dans son cours. Il consulte ensuite son horaire, les notes que l'enseignant publie et sa copie corrigée, jusqu'à 30 jours après la session.
- **Travaux à remettre** (version web) : publiez un devoir ou un laboratoire avec sa date de remise et ses fichiers exigés. L'étudiant télécharge l'énoncé et dépose sa copie, de son ordinateur ou en photo avec son téléphone ; l'application l'avertit s'il manque le PDF ou le fichier Excel. Les copies arrivent directement dans la correction.
- **Cours donné à plusieurs** : une équipe d'enseignants travaille sur la même version d'un cours (échéancier, examens, questions, labos, quiz), avec un enseignant par groupe. Les notes et les corrections restent propres à chacun.
- **Historique et corbeille** : chaque enregistrement d'une question garde la version précédente (30 dernières, bouton **Historique** de l'éditeur) ; une question supprimée ou renommée va dans la corbeille, d'où on la remet dans la banque.
- **Vos données restent chez vous** : tout fonctionne sur votre ordinateur ou votre serveur, sans service externe.

<table>
  <tr>
    <td width="50%"><img src="docs/assets/library.png" alt="Bibliothèque de questions filtrée par cours et par thème"><p align="center"><sub>Banque de questions</sub></p></td>
    <td width="50%"><img src="docs/assets/editor.png" alt="Éditeur de question avec l'énoncé LaTeX et ses variables"><p align="center"><sub>Éditeur de question LaTeX</sub></p></td>
  </tr>
</table>

## 🔒 Version 3.0.1 : mise à jour de sécurité

Une révision de sécurité de toute l'application. Rien ne change dans votre façon de travailler, sauf ces points :

- **Code et documents isolés sur le serveur web** : les vidéos manim (du code Python écrit par l'IA) et les
  conversions LibreOffice (.pptx, .odp, .doc, .odt) se font dans un conteneur à part, sans réseau et sans accès aux
  banques des enseignants ni aux comptes.
- **Les liens élèves expirent** (PDF des diapositives, simulations) le lendemain de la dernière date de
  l'échéancier, examens finaux compris. Les liens déjà distribués continuent de fonctionner.
- **Banques mieux cloisonnées** : une question ne peut plus lire ni modifier un fichier hors de sa banque, et une
  figure partagée ne peut plus exécuter de script dans l'application.
- **App de bureau** : un lien cliqué n'ouvre qu'une page web, un courriel ou un fichier de votre bibliothèque, et
  l'application locale refuse les pages web qui tentent de la piloter.
- **Exports CSV** (notes, Omnivox, correction) protégés contre les formules Excel cachées dans un nom.
- Protections contre les archives piégées (bombes ZIP) et les calculs démesurés qui pouvaient geler le serveur.

> [!IMPORTANT]
> **Serveur Docker** : téléchargez de nouveau `docker-compose.yml` avant de mettre à jour, il ajoute le service
> `isolation` :
> ```bash
> curl -O https://raw.githubusercontent.com/JoMeloche/cours_cegep_physique/main/docker-compose.yml
> docker compose pull && docker compose up -d
> ```
> Sans ce service, le mode Vidéo des simulations est indisponible et les diapositives se téléversent en PDF.
> L'app de bureau se met à jour comme d'habitude. Détails : [CHANGELOG](CHANGELOG.md) et [docs/securite.md](docs/securite.md).

## ✨ Nouveautés de la version 3.0

### 🧭 Un menu épuré

Cinq entrées au lieu de douze : **Mes cours**, **Planifier**, **Créer du matériel**, **Évaluer** et **Banque de
questions**, chacune avec ses onglets en haut de l'écran. Tout ce qu'on prépare pour les élèves est sous
**Créer du matériel** : Examen, Quiz, Labo, Devoir, Simulation, Exercices. Les anciennes adresses fonctionnent toujours.

### 🎬 Simulations

*Créer du matériel › Simulation* : décrivez une situation (ou partez d'une question de la banque) et l'IA locale
([Ollama](https://ollama.com), le même serveur que la *Correction assistée*) écrit :

- une **page interactive** (Canvas / JSXGraph, formules KaTeX, curseurs, valeurs en unités SI, boutons
  Lecture / Pause / Réinitialiser), qui fonctionne sans aucune ressource externe ;
- ou une **vidéo manim** de 8 à 18 s : brouillon 480p, puis **Rendre en HD (1080p)** dans une file d'attente.

Le code est vérifié avant d'être gardé (seulement des ressources locales, imports limités, temps de rendu borné) et
l'IA corrige elle-même ses erreurs jusqu'à deux fois ; une erreur dans l'aperçu propose **Corriger avec l'IA**. Un
tiroir montre le code, avec **Tester / Recompiler**. Huit modèles prêts à l'emploi permettent de commencer sans IA.
Une simulation se joint à une séance de l'échéancier : lien dans l'agenda `.ics` des élèves et page ou vidéo
intégrée à la semaine dans le cours Moodle. Les élèves l'ouvrent par un lien signé. Fichiers rangés dans
`simulations/<cours>/<nom>/`. L'image Docker inclut manim et ffmpeg (`WITH_MANIM=0` pour une image plus légère) ;
sur le serveur, les vidéos sont rendues dans un conteneur isolé, le service `isolation` de `docker-compose.yml`
(voir [docs/securite.md](docs/securite.md)). Ailleurs, sans manim, seul le mode interactif est offert.

<p align="center"><img src="docs/assets/simulations.png" alt="Créer du matériel › Simulation : simulation interactive masse-ressort avec ses paramètres, le bloc qui oscille et le graphique de la position" width="100%"></p>

### 📄 Devoirs et exercices supplémentaires

Tirés de la banque comme un examen, avec leur solutionnaire : une seule version, un en-tête simple (cours, titre,
date de remise), les questions à la suite sans espace de réponse ni points. Leurs structures sont gardées à part
(`exams/<cours>/devoir_<n>.yaml`, `exercices_<n>.yaml`).

### 📚 Trois banques de questions

- **Banque intégrée** : les questions fournies, inchangées (une partie rédigée avec l'aide d'une IA).
- **Ma banque** : les questions créées, importées ou modifiées ; une question intégrée modifiée devient la vôtre.
- **Banque des collègues** : les questions partagées, avec un filtre par enseignant.

L'examen, le devoir et les quiz choisissent leurs banques dans trois cases ; la Bibliothèque a un onglet par banque.
Les grands thèmes sont aussi découpés en **sous-thèmes** (ex. *Optique géométrique* → Miroirs courbes, Lentilles…),
qu'on peut choisir dans la structure d'un examen, dans un quiz et dans la Bibliothèque.

### 📥 Importer des documents PDF ou Word

*Banque de questions › Importer* (et un lien dans Labos, Échéancier et Plan de cours) : un `.pdf`, `.docx`, `.doc`
ou `.odt` devient des questions, un labo, un échéancier ou un plan de cours. Avec l'IA locale ou, toujours offert,
en copiant un prompt pour ChatGPT, Claude, Copilot ou Gemini et en collant sa réponse. Tout passe par un aperçu, et
les questions importées arrivent « à vérifier ».

### 🎓 Importer des questions de Moodle

*Banque de questions › Importer › Depuis Moodle* : un export « Format XML Moodle » (dans Moodle : *Banque de questions ›
Exporter*) ou une sauvegarde de cours `.mbz` qui inclut la banque de questions. Aucune IA. Vous choisissez les catégories
et le thème qui reçoit chacune ; les questions calculées gardent leurs variables, leurs intervalles et leur formule. Les
types sans équivalent (glisser-déposer, questions aléatoires, descriptions…) sont listés et laissés de côté.

### 📅 Échéancier : labos en local de labo

Le placement **Dans l'ordre** (par défaut pour un nouvel échéancier) garde l'ordre des séances : le type d'une
période devient son local, un labo ne va que dans un local de labo et la théorie va partout, donc les labos n'ont
plus besoin d'être chaque semaine. La durée d'un labo de la banque est comparée à la période : un labo de 2 h dans
une période de 1 h 30 est signalé. Les séances ont aussi un **code de couleur** (théorie, labo, examen, quiz,
révision, congé), dans l'aperçu, le PDF et l'agenda. Les échéanciers existants gardent leur placement.

### 🎨 Thèmes et logo du cégep

Chaque enseignant choisit sa couleur et le mode clair ou sombre (*Paramètres › Apparence*). L'administrateur, ou
l'app de bureau, règle l'**Identité du cégep** : nom et logo dans le menu et sur la page de connexion, couleur et
mode par défaut, et le texte d'accueil de la connexion.

### 🔄 App de bureau synchronisée avec le serveur du cégep

*Paramètres › Serveur du cégep* : l'app de bureau se connecte avec son compte de la version web. Le travail est
gardé sur l'ordinateur **et** sur le serveur (synchronisation dans les deux sens, à la demande ou toutes les
15 minutes, sans jamais rien effacer : la version la plus récente l'emporte et l'autre reste dans l'historique), et
les questions partagées par les collègues forment la banque des collègues, même hors ligne. Dans la version web,
*Paramètres › Ma sauvegarde* télécharge tout son travail en `.zip`.

## 🚀 Installation

### Application de bureau

Téléchargez l'installateur de votre système dans la [**dernière version**](https://github.com/JoMeloche/cours_cegep_physique/releases/latest).
LaTeX et la banque de départ sont inclus : rien d'autre à installer.

| Système | Fichier |
|---|---|
| <img src="https://img.shields.io/badge/-Windows-0078D4?logo=windows&logoColor=white" alt="Windows"> | `ExamGen-Setup.exe` (installation sans droits d'administrateur) |
| <img src="https://img.shields.io/badge/-macOS-000000?logo=apple&logoColor=white" alt="macOS"> | `.dmg` pour Apple Silicon (M1 et plus) ou Intel |
| <img src="https://img.shields.io/badge/-Linux-FCC624?logo=linux&logoColor=black" alt="Linux"> | `ExamGen-x86_64.AppImage` (toutes distributions) ou `.deb` (Debian, Ubuntu) |

**macOS et Linux en une commande** : ouvrez le Terminal et collez

```bash
curl -fsSL https://raw.githubusercontent.com/JoMeloche/cours_cegep_physique/main/install.sh | sh
```

Le script télécharge la bonne version pour votre ordinateur (Apple Silicon ou Intel, Linux x86_64) et l'installe :
`ExamGen.app` dans **Applications** sur macOS, `examgen` dans le menu des applications sur Linux. Relancez la même
commande pour mettre à jour.

**Mises à jour** : à partir de la version 3.6.0, l'application télécharge elle-même la version suivante et l'installe
quand vous cliquez « Redémarrer et installer ». Le téléchargement automatique se désactive dans *Paramètres › Général*.
Vos cours et vos questions ne sont pas touchés. La variable `EXAMGEN_NO_UPDATE_CHECK=1` coupe toute vérification.

> [!TIP]
> **Linux : fenêtre vide** (Fedora, Ultramarine, pilote graphique récent) : corrigé en 3.0.4, mettez à jour. Si la
> fenêtre reste vide, lancez `examgen --software` (rendu logiciel). Détails :
> [app/packaging/linux/README.md](app/packaging/linux/README.md#blank-window--graphics-problems).

### Application web avec Docker

Pour un usage dans le navigateur, sur votre poste ou sur un serveur partagé par le département.

1. Installez [Docker Desktop](https://www.docker.com/products/docker-desktop/) (Windows, macOS) ou Docker (Linux).
2. Dans un dossier vide, téléchargez le fichier [`docker-compose.yml`](docker-compose.yml) :
   ```bash
   mkdir examgen && cd examgen
   curl -O https://raw.githubusercontent.com/JoMeloche/cours_cegep_physique/main/docker-compose.yml
   ```
3. Lancez :
   ```bash
   docker compose pull && docker compose up -d
   ```
   L'image prête à l'emploi (Intel et ARM, LaTeX et banque de départ inclus) est téléchargée en quelques minutes.
   Ouvrez ensuite **http://localhost:8765**.
4. Créez le compte administrateur avec le code affiché par `docker compose logs examgen`
   (ou mettez `EXAMGEN_ADMIN_EMAIL` et `EXAMGEN_ADMIN_PASSWORD` dans `.env`). Un écran de bienvenue vous demande
   ensuite votre établissement, vos professeurs et vos cours.

**Comptes** : les demandes de compte s'approuvent ou se refusent dans **Utilisateurs**. Pour mettre l'application en ligne en HTTPS, voir [docs/securite.md](docs/securite.md).

Vos questions, échéanciers, labos, quiz, examens et PDF sont conservés dans le dossier **`mes_examens`** à côté de `docker-compose.yml`. Sauvegardez ce dossier.

| Action | Commande |
|---|---|
| Arrêter | `docker compose down` |
| Redémarrer | `docker compose up -d` |
| Mettre à jour | `docker compose pull && docker compose up -d` (3.0.1 : téléchargez d'abord le nouveau `docker-compose.yml`) |
| Rester sur une version | `EXAMGEN_VERSION=3.7.0` dans `.env` (par défaut : `latest`) |
| Construire depuis le code source | dans un clone du projet : `docker compose up -d --build` |
| Changer le port ou le dossier de données | copiez `.env.example` en `.env` et modifiez-le |

> [!NOTE]
> Votre bibliothèque dans `mes_examens` n'est jamais écrasée par une mise à jour : la banque de départ
> n'est copiée que si le dossier `questions` est vide.

### Depuis le code source

Voir [app/README.md](app/README.md) (Python 3.11+, Node 20+ et une installation LaTeX). En ligne de commande :
`examgen generate` (dont `--exam final` et `--professor` répété pour plusieurs professeurs), `validate`, `import-folder`, `serve` et `create-admin`.

## 🏫 Adapter l'application à votre cégep

Tout se fait dans **Paramètres** :

- **Établissement, logo, professeurs** : imprimés sur la page couverture (un ou plusieurs professeurs par examen).
- **Cours** : dossier, code imprimé (ex. `203-NYC-05`), discipline, nom, groupe. Un cours peut **utiliser la banque  d'un autre dossier** : votre `203-NYC-05` peut piger dans les questions du dossier `203-SN3-RE` sans rien renommer.
- **Noms des fichiers** : modèle avec `{course} {exam} {session} {version} {date} {year}`.
- **Sessions** : lettre par mois (A = automne, H = hiver, E = été par défaut).
- **Page couverture** : consignes et note en LaTeX.

La structure de chaque examen (thèmes, nombre de questions, points, titre) se règle dans l'écran **Générer un examen** et s'enregistre pour la prochaine fois. Le calendrier de la session et l'horaire du cours se règlent dans **Échéancier**.

<p align="center"><img src="docs/assets/settings.png" alt="Écran Paramètres : apparence, identité du cégep, serveur du cégep, établissement et noms des fichiers" width="85%"></p>

## 📝 Ajouter des questions

Écran **Nouvelle question** : l'énoncé en LaTeX, où chaque `\v{nom}` devient une variable ; une ligne par variable (intervalle, type de nombre, unité) ; le temps estimé ; la difficulté ; puis la solution (automatique, réponses seulement ou LaTeX). Le bouton **Tester** compile la question avec 5 jeux de valeurs avant l'enregistrement.

```latex
L'énergie mécanique d'un système bloc-ressort est de \qty{\v{Em}}{J}.
La masse du bloc est de \qty{\v{Masse}}{g} et la constante de rappel est de \qty{\v{K}}{N/m}.
```

Une figure TikZ peut utiliser les mêmes variables, elle sera redessinée pour chaque version. Le format des fichiers est décrit dans [docs/question_format.md](docs/question_format.md). Vous avez de bonnes questions ?
[Proposez-les](CONTRIBUTING.md#proposer-des-questions) pour la banque commune.

## 🗂️ Contenu du dépôt

| Dossier | Contenu |
|---|---|
| `app/backend/` | Moteur Python (`examgen`) : tirage des valeurs, solutions SymPy, LaTeX, échéancier, exports Moodle, API FastAPI |
| `app/frontend/` | Interface React + Tailwind |
| `app/packaging/` | Applications de bureau Windows, macOS et Linux |
| `questions/<cours>/<thème>/` | La banque : `nom.tex` (énoncé), `nom.yaml` (variables, temps, difficulté, solution), `nom.sol.tex` |
| `figures/` | Images des questions |
| `exams/<cours>/examen_<N>.yaml` | Structure des examens (`examen_final.yaml` pour le final), des devoirs (`devoir_<N>.yaml`) et des exercices (`exercices_<N>.yaml`) |
| `calendars/<session>.yaml` | Calendrier d'une session : congés, journées échangées, examens finaux |
| `echeanciers/<cours>/` | Échéanciers d'un cours, par session (un fichier peut contenir plusieurs groupes) |
| `labs/<cours>/` | Banque de laboratoires |
| `simulations/<cours>/<nom>/` | Simulations : page interactive (`sim.html`) ou scène manim (`scene.py`) et ses vidéos |
| `slides/<cours>/` | Diapositives des séances (PowerPoint et PDF) |
| `plans_de_cours/<cours>.yaml` | Plans de cours |
| `formulas/<cours>.tex` | Aide-mémoires imprimés à la fin des copies |
| `config.yaml` | Configuration de départ (sans établissement ni professeur) |
| `docs/` | Formats des questions et des labos, cours Moodle, sécurité, captures d'écran |
| `legacy/` | L'examen SN3 d'origine, fait à la main, d'où la banque a été importée |

## 🤝 Contribuer

Les contributions sont les bienvenues : questions, labos, corrections, traductions, code. Lisez le [guide de contribution](CONTRIBUTING.md) et le [code de conduite](CODE_OF_CONDUCT.md). Pour signaler un problème de sécurité, voir [SECURITY.md](SECURITY.md) ; le modèle de sécurité de la version web est décrit dans [docs/securite.md](docs/securite.md).

- 🐛 [Signaler un bogue](https://github.com/JoMeloche/cours_cegep_physique/issues/new?template=bug_report.yml)
- 💡 [Proposer une idée](https://github.com/JoMeloche/cours_cegep_physique/issues/new?template=feature_request.yml)
- 📝 [Proposer une question](https://github.com/JoMeloche/cours_cegep_physique/issues/new?template=question_submission.yml)

## 📄 Licence

[MIT](LICENSE) : libre d'utiliser, modifier et partager, en conservant l'avis de licence.

---

<a id="english"></a>

<p align="center"><a href="#readme">Français</a> · <b>English</b></p>

# CourseGen (English)

**CourseGen** (formerly ExamGen) builds a whole semester of a college course from your LaTeX files. **Exams**, a day-by-day dated
**schedule** (échéancier), **labs** and **quizzes** come from the same bank and stay linked: move a session and the lab
due date, the quiz deadline and the exam date follow. One click then exports the complete course to **Moodle**.
Version 1 was an exam generator only; it still does that, with one exam PDF and one solution PDF per version
(e.g. `203-NYC-05_Examen_1_A26_v1.pdf`). The interface is in French; it was built for Québec cégeps but works for any
course that uses LaTeX. Only the project name changed: the installers, the app, the `examgen` command and the Docker
image keep their current names, so the install and update commands below are unchanged.

The app opens on **Mes cours** (My courses): the steps of a semester and one card per course leading to its schedule,
course outline, labs, quizzes, exams and question bank. The menu has five sections with tabs: *Mes cours*,
*Planifier* (Échéancier, Plan de cours), *Créer du matériel* (Exam, Quiz, Lab, Homework, Simulation, Exercises),
*Évaluer* (exported documents, AI-assisted grading, marks, statistics) and *Banque de questions*.

**New in 3.0.1 (security update)**: manim videos and LibreOffice conversions run in an isolated `isolation`
container on the web server (no network, no teachers' data); student links expire the day after the schedule's last
date; question files can no longer reach outside their bank; shared figures cannot run scripts; the desktop app only
opens web, e-mail and library links and refuses DNS-rebinding pages; CSV exports are protected against formulas.
**Docker servers: download the new `docker-compose.yml`, then `docker compose pull && docker compose up -d`.**

**New in 3.0**
- 🎬 **Simulations**: describe a situation (or start from a bank question) and a local AI (Ollama) writes either an
  **interactive page** (Canvas/JSXGraph, KaTeX, sliders, play/pause/reset, no external resources) or a **manim
  video** (480p draft, then a queued 1080p render). Code is checked before it is kept and the AI repairs its own
  errors; eight starter models work without AI. Simulations attach to schedule sessions (student `.ics` link, embedded
  in the Moodle course). The Docker image ships manim and ffmpeg (`WITH_MANIM=0` for a smaller image).
- 📄 **Homework and extra exercises** drawn from the bank like an exam: one version, simple header, no answer space,
  with solutions.
- 📚 **Three question banks**: integrated, mine (created, imported or edited questions) and colleagues' (shared, with
  a per-teacher filter); topics split into optional **subtopics**.
- 🎓 **Import Moodle questions** from a Moodle XML export or a `.mbz` course backup, without an AI.
- 📥 **Import PDF or Word documents** (.pdf, .docx, .doc, .odt) into questions, a lab, a schedule or a course
  outline, with the local AI or any chatbot through a copied prompt; everything goes through a preview.
- 📅 **Schedule**: the *Dans l'ordre* placement keeps séances in order and puts labs only in lab rooms, so labs need
  not be weekly; a bank lab longer than its period is flagged; séances are colour-coded.
- 🎨 **Themes**: per-teacher colour and light/dark mode; the admin sets the cégep name, logo, default theme and
  sign-in welcome text.
- 🔄 **Desktop app synced with the cégep server**: sign in with the web account, two-way sync on demand or every
  15 minutes (nothing is ever deleted; the older copy stays in history) and colleagues' shared questions offline.

## ✨ Features

**Exams**
- 🎲 **Automatic versions**: fresh values drawn from each variable's range, or different questions per version;
  multiple-choice answers shuffled.
- 🧮 **Computed solutions**: step-by-step with SymPy, answers only, or a hand-written LaTeX solution.
- ✍️ **LaTeX questions**: editor with highlighting, `\v{m}` variables, images, and a **Test** button that compiles
  the question with 5 sets of values before saving.
- 📐 **TikZ figures** in 100+ questions and 40 solutions, redrawn from each version's values.
- 🗓️ **Any number of exams per course plus a final exam** drawing from every topic; custom title on each exam.
- 🏷️ **Printed course code** different from the bank folder (e.g. `203-NYC-05` using the `203-SN3-RE` bank).
- 📚 **Starter bank**: 1409 physics questions (mechanics, E&M, waves & modern physics, upgrading courses).
- 👩‍🏫 **Several teachers per exam**: pick them in **Générer un examen** (remembered per course); the cover page prints
  "Professeurs : A, B et C" and **Examens produits** lists every name. The plural label is set in Settings › Cover page.
- 🔢 **Draw number**: shown large and explained plainly (same number, same exam), printed on the solutions; **Refaire**
  reopens an exported exam with its number and every setting.
- 🔑 **Answer key** on one page for every version; 🧾 **points per part** (a, b, c…) with grading notes.
- 🔁 **Make-up exam** (reprise) with none of the regular exam's questions; 📄 **formula sheets** per course or exam.
- 🖨️ **Print-ready**: footer with version and page number, one print bundle with versions alternating, double-sided aware.
- ♿ **Adapted copies**: extra time, larger text, sans-serif font, line spacing, one question per page.
- 🎯 **Competencies**: topics map to competency elements; the exam screen shows the coverage of each element.

**Échéancier (course schedule)**
- Semester calendar with holidays, day swaps ("Friday follows a Monday schedule") and the final-exam period;
  weekly schedule (days, length, lecture or lab, room); ordered sessions that each get a date.
- Live preview that flags extra sessions and free periods; PDF; an exam session opens the exam screen pre-filled.
  Duplicate a schedule for another semester or group.
- 🖼️ **Class slides**: upload a PowerPoint per session, converted to PDF with LibreOffice (or upload the PDF); teacher
  views link the PowerPoint, students only get the PDF through a signed public link (`EXAMGEN_PUBLIC_URL` on a server).
- 📆 **Calendar (`.ics`)**: the **Agenda** button gives one file per group, in a student and a teacher version. Timed
  events in Québec time with the room when periods have a start time, all-day events otherwise; topics, activity,
  hand-ins, notes and exam coverage in each event, plus hand-in and quiz-closing events. Imports into Google, Apple,
  Outlook and Moodle; re-importing an updated file updates the same events.
- 📥 **Import an agenda (`.ics`)** from Google, Outlook, Apple or CourseGen as a new schedule, without AI: weekly
  timetable, sessions, exams, hand-ins and dates, reviewed before anything is saved.
- 👥 **Several groups per course**: one échéancier for all groups; sessions, labs, exams and quizzes are shared, each
  group has its own weekly timetable, rooms and dates. PDF, lab due dates, `.ics`, quiz dates and the Moodle course
  (group overrides) are per group.
- 📁 **Course folder** `Teacher/Session/Course/` (e.g. `Jo/A26/203-SN3-RE/`) with `Examens`, `Echeancier`,
  `Laboratoires`, `Quiz` and `Moodle` subfolders, shared by the groups; generated exams are saved there.

**Course outline (plan de cours)**
- Program, weighting, teachers and office hours, competency and elements, evaluations (suggested from the schedule),
  weekly calendar, materials and policies, as a PDF dated from the chosen échéancier.
- One editable template per cégep: logo, header and footer, colour, layout, section order, mandatory texts (PIEA…),
  raw LaTeX blocks; picked per course, shared with colleagues as one JSON file (logo included).

**Labs**
- A LaTeX lab bank with editor and PDF preview. Header with the course (top left), the semester **A26** (top right) and
  "Laboratoire 8 : Transferts de chaleur" centred. A **Travail à remettre** box with several variants per lab, chosen
  per semester. Linked to a session, the lab gets its number and due date. A **grading grid** prints with the lab and
  grades the Moodle assignment. Format: [docs/lab_format.md](docs/lab_format.md).

**Quizzes and Moodle**
- Quizzes made of bank questions, attached to a session (open the previous class day, close 23:59 the day before).
  One click creates a preparation quiz for each lecture.
- **Moodle XML export**: conceptual questions as multiple choice, problems as **calculated** questions with
  per-student values, LaTeX via MathJax, images and TikZ included. Bank questions import into Moodle 5.1.
- **Whole course as a Moodle backup (`.mbz`)**: weekly sections with a to-do box, the schedule PDF and the student `.ics`, quizzes with dates,
  lab PDFs with assignments, exams in the course calendar. See [docs/moodle_course.md](docs/moodle_course.md) (French).

**AI-assisted grading (optional, local)**
- A vision model running on your own GPU through Ollama reads each scanned copy (name, version, final answers); the app
  grades them against the key of that student's version, flags doubtful reads, and you confirm every copy. Lab reports
  (PDF, photos, Excel) get suggested points and comments per grid criterion. Off until an Ollama address is set.
  Copies can be photographed with a phone through a QR code. One multimodal model does everything (`qwen3.5:9b` by
  default; `qwen3.5:4b` for 6 GB GPUs, `qwen3.6:27b` for 24 GB). Needs an NVIDIA GPU with 6 GB (8–16 GB recommended)
  or an Apple Silicon Mac with 16 GB+, or another PC on the network running Ollama.
  Confirmed copies are kept as fine-tuning examples. See [docs/correction_ia.md](docs/correction_ia.md) (French).

**Sharing and accounts**
- Export a whole course as a `.cours` file and import it elsewhere; nothing is overwritten.
- Web app: account requests approved by an administrator, one bank per teacher, share questions, labs or a whole
  course with everyone or chosen colleagues, who copy and adapt it.
- Question **history** (last 30 saves) and a **trash** to restore deleted questions.
- 🔒 **Local first**: runs on your computer or your own server; no external service.

## 🚀 Install

**Desktop app**: download the installer for your system from the
[latest release](https://github.com/JoMeloche/cours_cegep_physique/releases/latest): `ExamGen-Setup.exe` (Windows),
`.dmg` (macOS, Apple Silicon or Intel), `.AppImage` or `.deb` (Linux). LaTeX and the starter bank are included.
On macOS or Linux, install or update in one command:

```bash
curl -fsSL https://raw.githubusercontent.com/JoMeloche/cours_cegep_physique/main/install.sh | sh
```

From 3.6.0 on, the desktop app downloads the next version by itself and installs it when you click « Redémarrer et
installer » (automatic download can be turned off in *Paramètres › Général*).

**Web app with Docker**:

```bash
mkdir examgen && cd examgen
curl -O https://raw.githubusercontent.com/JoMeloche/cours_cegep_physique/main/docker-compose.yml
docker compose pull && docker compose up -d   # ready-made image (Intel and ARM) with LaTeX and the starter bank
```

Open **http://localhost:8765** and create the administrator account with the code shown by
`docker compose logs examgen` (or set `EXAMGEN_ADMIN_EMAIL`/`EXAMGEN_ADMIN_PASSWORD` in `.env`); a welcome
screen then asks for your institution, professors and courses. Account requests are approved under **Utilisateurs**.
HTTPS deployment and the security model: [docs/securite.md](docs/securite.md) (French).
Your data lives in the **`mes_examens`** folder next to `docker-compose.yml`.
Stop: `docker compose down`. Update: `docker compose pull && docker compose up -d`. Pin a version with
`EXAMGEN_VERSION=3.7.0` in `.env`; build from a source clone with `docker compose up -d --build`.
Port and data folder: copy `.env.example` to `.env`.

**From source**: see [app/README.md](app/README.md). CLI: `examgen generate` (incl. `--exam final`, `--professor` repeated for several teachers), `validate`,
`import-folder`, `serve`, `create-admin`.

## 🏫 Adapting it

**Settings** covers institution, logo, professors, courses (printed code, and a course can draw from another course's
question folder), file-name pattern, session letters and cover-page text. Exam structures are set in **Générer un examen**,
the semester calendar and weekly timetable in **Échéancier**. Formats: [questions](docs/question_format.md),
[labs](docs/lab_format.md).

## 🤝 Contributing

Questions, labs, fixes, translations and code are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md),
the [Code of Conduct](CODE_OF_CONDUCT.md) and [SECURITY.md](SECURITY.md).

## 📄 License

[MIT](LICENSE).
