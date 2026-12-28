# Journal des modifications / Changelog

Toutes les modifications notables sont consignées ici. Format inspiré de
[Keep a Changelog](https://keepachangelog.com/fr/1.1.0/), versions selon [SemVer](https://semver.org/lang/fr/).
All notable changes are listed here, following Keep a Changelog and Semantic Versioning.

## [Non publié / Unreleased]

## [3.8.0] - 2026-12-28

Dans l'application web, les étudiants téléchargent leurs devoirs et leurs laboratoires et y déposent leur copie, aussi
avec leur téléphone. Les reprises d'examen se corrigent avec leur propre corrigé.
In the web app, students download their homework and lab reports and hand them in, also from their phone. Make-up exams
are graded with their own key.

### Ajouté
- **Application web : les étudiants téléchargent et déposent leurs devoirs et leurs laboratoires.** Dans *Évaluer →
  Travaux à remettre*, l'enseignant publie un travail à ses groupes : énoncé, date de remise, fichiers exigés, retards
  acceptés ou non. L'étudiant le trouve dans l'onglet **Travaux** de son espace, dépose ses fichiers et peut les
  remplacer tant que la correction de sa copie n'est pas commencée. S'il manque un format exigé (PDF, Excel…), il en est
  averti ; il peut déposer quand même et compléter ensuite. Au laboratoire, une seule copie suffit pour l'équipe.
  Students download and hand in homework and lab reports in the app, with a warning when a required file is missing.
- **Dépôt avec le téléphone.** Sur un téléphone, l'étudiant prend ses pages en photo directement ; sur un ordinateur, un
  code QR ouvre la même page sur son téléphone. Les photos deviennent un seul PDF.
  Students can photograph their pages with their phone; the photos become one PDF.
- **Correction : les copies déposées sont déjà là.** Elles arrivent dans la correction du devoir ou du laboratoire, au
  nom de l'étudiant, avec l'heure du dépôt, le retard et les fichiers manquants. L'enseignant lance la lecture par l'IA
  ou choisit **Corriger moi-même**, sans IA.
  Handed-in copies land directly in the grading page, which can now also be used without the AI.

### Corrigé
- **Correction : les reprises ont enfin leur version.** La reprise d'un examen produit se choisit dans « Examen
  produit », et « Reprise » fait partie des versions d'une copie dans la correction de l'examen régulier, même déjà
  commencée. Ses copies sont corrigées avec son propre corrigé et leurs notes vont dans l'évaluation de la reprise. Une copie
  relue par l'IA garde la version choisie par l'enseignant.
  Make-up exams can be chosen when grading: their copies are graded with their own key and their marks go to the make-up's results.

## [3.7.0] - 2026-12-26

Dans l'application web, les étudiants peuvent avoir un compte en lecture seule : horaire, notes, copie corrigée et, si
l'administrateur l'active, notes de cours. La correction accepte des commentaires audio.
In the web app, students can have a read-only account: schedule, marks, corrected copy and, when the administrator turns
them on, course notes. Grading takes voice comments.

### Ajouté
- **Correction : des commentaires audio sur les copies.** « Commentaire audio » enregistre votre voix sur une question,
  un critère, un endroit de la copie ou le commentaire général ; vous continuez de défiler et d'écrire sur la copie en
  parlant. Pause, réécoute, reprise et suppression. Un fichier audio (note vocale du téléphone) convient aussi. Les
  enregistrements sont remis en MP3 avec la copie corrigée, nommés d'après leur pastille, et joints au PDF. Un
  étudiant qui a un compte les écoute aussi dans son espace, quand sa copie corrigée est publiée.
  Voice comments on a student's copy, handed back as MP3 files with the corrected PDF.
- **Application web : comptes étudiants, en lecture seule.** « Créer un compte » demande d'abord *Enseignant* ou
  *Étudiant*. L'étudiant donne son prénom, son nom, son numéro d'admission (DA) et choisit son enseignant. Celui-ci, et
  lui seul, accepte chaque étudiant dans son cours et son groupe (menu **Étudiants**), avec un avertissement si le nom
  ou le DA contredit ses notes. L'étudiant voit alors son horaire (et peut l'ajouter à son agenda), ses notes par
  question et sa copie corrigée en PDF, jamais rien des autres. L'accès se ferme 30 jours après la fin de la session.
  Read-only student accounts: each teacher accepts their own students one by one; access ends 30 days after the semester.
- **Notes : publier une évaluation aux étudiants.** Les notes restent cachées jusqu'à ce que l'enseignant les publie,
  avec ou sans la copie corrigée. L'application dit quels étudiants acceptés n'ont pas de note reliée à leur compte.
  Marks stay hidden from students until the teacher publishes them.
- **Application web : notes de cours publiées selon l'échéancier (option).** Un administrateur l'active dans
  *Utilisateurs*. Chaque enseignant ajoute alors des PDF (20 Mo au plus) aux séances de son échéancier et choisit quand
  ils deviennent visibles : tout de suite, avant, le jour du cours ou le lendemain. La date suit celle du groupe, les
  congés et les changements d'horaire. Les étudiants acceptés les ouvrent dans leur horaire ou dans l'onglet *Notes de
  cours*. Les notes suivent le cours quand on duplique l'échéancier ou l'exporte (`.cours`).
  Optional course notes: PDFs attached to a class open to accepted students on its date.

### Modifié
- L'accueil et l'horaire des étudiants sont calculés une fois par classe, et non pour chaque étudiant.
- Une copie confirmée dans la Correction assistée met ses notes à jour aussitôt, sans attendre l'ouverture de Notes. Une
  copie donnée à un autre étudiant ne garde plus le nom, le DA et le groupe du premier.
- La limite de connexions par adresse IP ne compte que les échecs : une classe entière peut se connecter du cégep.

### Corrigé
- **Correction : une page où l'IA se répète sans fin ne bloque plus toute la copie** (« Ollama a répondu 500 : prediction
  aborted, token repeat limit reached »). La page est relue jusqu'à deux fois avec d'autres réglages. Si le modèle se
  répète encore, le reste de la copie est gardé et la page est signalée, à lire vous-même.
  A page on which the model loops is retried with other settings, then left to the teacher; the rest of the copy is kept.

## [3.6.0] - 2026-12-24

Les applications de bureau se mettent à jour elles-mêmes, tout est classé par session puis par cours, et la correction
permet d'écrire sur la copie, d'ajouter des copies plus tard et de télécharger les copies corrigées. Aussi : une version
Word de chaque document, et les graphiques, zones de texte et images d'un Excel.
The desktop apps update themselves, everything is filed by semester then course, and grading lets you write on the copy,
add late copies and download corrected ones. Also: a Word version of every document, and a workbook's charts, text boxes
and pictures.

**Applications de bureau : installez cette version à la main une dernière fois.** Les suivantes arriveront d'elles-mêmes.
Desktop apps: install this version by hand one last time; the next ones arrive by themselves.

### Ajouté
- **Applications de bureau : mise à jour automatique.** L'application télécharge la nouvelle version en arrière-plan,
  la vérifie (SHA-256 publié par GitHub), puis l'installe et se rouvre quand vous cliquez « Redémarrer et installer ».
  Rien ne s'installe sans ce clic. *Paramètres › Général* montre la version, permet de vérifier maintenant et de
  désactiver le téléchargement automatique. Windows, macOS, AppImage et `.deb` (mot de passe demandé).
  The desktop apps download the next version by themselves and install it on one click.
- **Tout est classé par session, puis par cours.** Mes cours, Documents produits, Correction assistée et Notes
  regroupent leur contenu par session (la plus récente ouverte, les autres repliées), puis par cours. Deux menus,
  session et cours, limitent l'affichage ; le choix suit d'une page à l'autre, Statistiques comprise. Une correction de
  laboratoire ou avec un barème se range dans la session (et le cours) de votre choix, au départ ou plus tard, et ses
  notes suivent. Les corrections déjà faites sont classées d'après leur examen, leur laboratoire ou leur date.
  Everything is filed by semester, then by course, with one choice shared by every page; a correction can be moved to
  another semester or course and its marks follow.
- **Correction : ajouter des copies plus tard.** Dans une correction déjà commencée ou terminée, le bouton « Ajouter
  des copies » reçoit la copie d'un étudiant oublié ou qui a fait l'examen plus tard (fichiers, zip ou téléphone), même
  pendant une lecture. Elle est lue avec la même clé ou la même grille ; les copies déjà corrigées ne changent pas. Un
  zip téléchargé de nouveau n'ajoute que les étudiants qui n'ont pas encore de copie.
  Late copies can join an existing correction without touching the ones already graded.
- **Correction : écrire sur la copie au stylet, au doigt ou à la souris.** « Stylo » ouvre la copie (en plein écran
  sur un téléphone ou une tablette) avec un stylo, un surligneur, une gomme, cinq couleurs, trois épaisseurs, annuler
  et rétablir. Dès qu'un stylet touche l'écran, le doigt fait défiler et la main posée ne laisse pas de trace ; deux
  doigts agrandissent. Chaque trait est enregistré aussitôt, et ceux d'un autre appareil s'ajoutent sans s'écraser.
  Draw on the student's copy with a pen, a finger or the mouse, on a phone, tablet or computer.
- **Correction : des commentaires n'importe où sur la copie, et ceux de l'IA pour un examen.** « Ajouter » épingle un
  commentaire tapé sur une page ou une cellule. L'IA explique maintenant chaque partie d'examen qui a perdu des points
  (à la lecture, ou avec « Commentaires de l'IA » pour une copie déjà lue) ; vous modifiez, remplacez ou effacez.
  Typed comments anywhere on the copy; the AI now comments the exam parts that lost points.
- **Correction : télécharger les copies corrigées.** Un PDF par copie : la note, les points et les commentaires, puis
  les pages avec vos traits et les commentaires dans la marge. Une copie à la fois, ou tout le groupe dans un ZIP
  (copies confirmées ou toutes) avec les notes en CSV.
  Corrected copies as PDF, one by one or the whole group in a ZIP with the grades.
- **Correction : les graphiques, zones de texte et images d'un Excel, à leur place.** Le visualiseur du classeur
  montre maintenant, par-dessus les cellules et là où l'étudiant les a mis, ses graphiques (nuage de points, courbe,
  barres, aires, secteurs) dessinés à partir de leurs données, avec titres, axes et courbe de tendance (équation et R²
  quand ils sont affichés), ses zones de texte et ses images. Un bouton les cache pour voir les cellules dessous.
  Charts, text boxes and pictures of a student's workbook, drawn over its cells in the grading viewer.
- **Correction : l'IA lit aussi les zones de texte et les images d'un Excel.** Avant, elle ne recevait que les cellules
  et une description des graphiques (sans leur position) ; une analyse écrite dans une zone de texte lui échappait.
  Elle reçoit maintenant chaque zone de texte, chaque graphique (avec sa droite de tendance calculée : pente,
  ordonnée à l'origine, R²) et chaque image décrite par le modèle de vision, avec la feuille et la cellule où il se
  trouve. The AI now reads a workbook's text boxes, pictures and charts with their place.
- **Une version Word (`.docx`) de chaque document.** Partout où l'application donne un PDF (examens, solutionnaires,
  copies adaptées, clé de correction, devoirs, laboratoires, échéancier, plan de cours, aperçus), un bouton « Word »
  donne le même document à modifier : équations Word natives, listes, tableaux, en-têtes et pieds de page ; les
  schémas sont des images. Aussi en ZIP (« Tout en Word », « Labos (Word) »). Les examens déjà produits en ont une,
  sans les refaire. Dans l'application de bureau, le document s'ouvre dans Word, et une version que vous avez modifiée
  n'est jamais écrasée. Seul le PDF d'impression (versions en alternance) n'existe qu'en PDF.
  A Word version of every PDF the app makes, with native Word equations, one by one or in a ZIP, also for exams
  already produced; the desktop app never overwrites a version you edited.

### Corrigé
- **Notes : des copies confirmées n'y arrivaient pas.** Quand les versions d'un examen ont des questions différentes, une
  copie dont une partie valait plus que la même partie de l'autre version était laissée de côté sans avertissement. Le
  numéro de DA entré à la main est maintenant gardé aussi quand la copie de l'étudiant est confirmée. Confirmed copies of an exam whose versions differ no longer go missing from the marks.
- **Applications de bureau : les images des copies numérisées.** La bibliothèque d'images (Pillow) était exclue des
  versions Windows, macOS et Linux, alors que la mise en image des PDF en a besoin.
  Desktop builds now include Pillow, needed to render scanned copies.

## [3.5.0] - 2026-12-22

Un cours donné à plusieurs (équipes, un enseignant par groupe, accueil par session), les commentaires épinglés sur
la copie avec un visualiseur Excel, la « Note de l'IA » activée ou non, l'import d'un échéancier à partir d'un
agenda (.ics), l'import des questions de Moodle (XML ou .mbz), et un PDF d'échéancier sans avertissements.
A course taught by several teachers (teams, a teacher per group, home page by session), comments pinned on the
student's copy with an Excel viewer, automatic points on or off, schedule import from an .ics calendar, question
import from Moodle (XML or .mbz), and a schedule PDF without warnings.

**Serveur web : mettre à jour `deploy/Caddyfile`** sur le serveur (600 Mo permis pour `/api/import/moodle`), sinon
l'import d'une sauvegarde Moodle reste limité à 25 Mo.
Web server: update `deploy/Caddyfile` (600 MB allowed for `/api/import/moodle`), otherwise Moodle imports stay
capped at 25 MB.

### Ajouté
- **Correction : les commentaires sur la copie, et un visualiseur Excel.** Chaque commentaire d'un rapport de
  laboratoire, et chaque partie corrigée d'un examen, est épinglé à l'endroit qu'il vise (page et hauteur, ou cellule
  d'un classeur) et s'affiche dans la marge de la copie, à la même hauteur ; on modifie points et commentaire
  directement sur la copie, on glisse une pastille pour la déplacer. Les fichiers Excel et CSV d'une copie s'ouvrent
  dans un onglet (feuilles, cellules, formules, graphiques). Mode « Copie en grand » pour corriger sans côte à côte.
  Comments pinned on the student's pages and cells, an Excel/CSV viewer, and a full-width copy mode in grading.
- **Correction : « Note de l'IA » activée ou non**, pour tous les types (examen produit, examen avec un barème,
  laboratoire). Désactivée, la lecture, la clé, la démarche et les commentaires restent, et le professeur donne chaque
  note en s'y fiant ; le commutateur s'applique aussi aux copies déjà lues, sans nouvelle lecture.
  Automatic points on/off for every kind of grading: reads and comments always, the teacher grades.
- **Importer un échéancier à partir d'un agenda (`.ics`).** Dans Échéancier, « Importer un agenda (.ics) » lit un
  fichier exporté de Google Agenda (`.ics` ou `.zip`), d'Outlook, d'Apple Calendrier ou de CourseGen, sans IA :
  l'horaire de la semaine, les séances, les examens, les remises et les locaux. Les dates du fichier sont gardées :
  une semaine sans cours devient un congé et un cours déplacé un changement d'horaire. On choisit le cours parmi les
  autres événements, un calendrier existant ou un nouveau, et tout est montré dans un aperçu avant la création.
  Import a schedule from an `.ics` file (Google, Outlook, Apple or CourseGen), without AI, with a preview.
- **Importer des questions depuis Moodle.** *Banque de questions › Importer › Depuis Moodle* lit un export « Format XML
  Moodle » ou une sauvegarde de cours (.mbz), sans IA : choisissez les catégories et le thème qui reçoit chacune, puis
  vérifiez l'aperçu avant l'ajout. Choix multiples, vrai/faux, numériques, réponses courtes, compositions,
  appariements et cloze sont convertis en LaTeX avec leurs images et leurs équations ; les questions calculées gardent
  leurs variables, leurs intervalles et leur formule. Les questions déjà dans la banque sont signalées.
  Import questions from Moodle (Moodle XML export or .mbz course backup), without an AI.
- **Donner un cours à plusieurs.** Dans l'application web, le bouton « Donner un cours à plusieurs » (accueil) ou
  « Collaborer » (échéancier) crée une équipe à partir d'une version d'un cours. Tous les membres travaillent sur le
  même échéancier, les mêmes examens, questions, labos, quiz et diapositives. Si un collègue a enregistré entre-temps,
  l'application le dit avant de remplacer sa version. Les notes, les corrections et les copies restent propres à
  chaque enseignant.
  Co-teaching teams: several teachers edit the same version of a course; marks stay private to each teacher.
- **Un enseignant par groupe.** Onglet Horaire de l'échéancier : le nom choisi est imprimé sur l'échéancier du groupe
  et dans son cours Moodle, et l'échéancier s'ouvre sur votre groupe.
  A teacher for each group.
- **Accueil : n'afficher qu'une session.** Le menu en haut de « Mes cours » garde seulement les cours de la session
  choisie ; le choix est mémorisé.
  The home page can show a single session.

### Modifié
- **Échéancier : le PDF n'affiche plus les avertissements** (séances de trop, périodes libres, local de labo…). Ils
  restent visibles dans l'application. Schedule warnings no longer appear in the exported PDF.

## [3.4.0] - 2026-12-20

Un barème par défaut préparé à partir du fichier d'un examen fait ailleurs, les graphiques et schémas des fichiers
qui ne sont plus manqués, le zip des travaux remis de Moodle ou d'Omnivox déposé tel quel dans la correction, les
travaux remis en équipe, et une corbeille avec « Annuler » pour tout ce qu'on supprime.
A default barème drafted from the file of an exam made elsewhere, charts and drawings in files no longer missed,
the Moodle or Omnivox submissions zip dropped straight into grading, team submissions, and a trash with Undo for
everything that gets deleted.

### Ajouté
- **Barème par défaut pour un examen qui n'a pas été produit par l'application.** Dans « Examen avec un barème »,
  déposez le questionnaire (PDF, Word, photos, .tex) et son corrigé si vous l'avez : chaque page est examinée par le
  modèle de vision et le barème arrive prêt à ajuster (questions, sous-questions, choix, points imprimés ; sinon
  20 points par question à développement et 20 points pour les choix multiples, ramenés au total imprimé). Les
  valeurs du corrigé rendent les parties corrigeables automatiquement. Sans IA, le barème est tiré du texte.
  A default barème drafted from the exam's own file for exams made outside the app.
- **Rien n'est manqué dans les fichiers.** Les graphiques et schémas dessinés en vectoriel dans un PDF (LaTeX/TikZ,
  Word, Excel) sont maintenant repérés et importés comme figures, à leur place dans le texte ; les graphiques Word et
  Excel sont lus avec leurs données (axes, séries, courbe de tendance) ; un schéma en formes Word est signalé. En
  correction, l'image de chaque page est regardée même pour un PDF tapé (réponses au stylet, lettres encerclées,
  schémas), et les figures d'un rapport de laboratoire tapé sont décrites avant la correction.
- **Correction : déposer le zip des travaux remis de Moodle ou d'Omnivox.** Le zip « Télécharger tous les travaux
  remis » donne une copie par étudiant, avec le nom de la plateforme ; les fichiers d'un même étudiant restent
  ensemble même si tous s'appellent « rapport.pdf ». Textes en ligne, rétroactions et fichiers non pris en charge
  sont ignorés et listés. Le serveur web (Caddy) accepte 600 Mo pour cet envoi.
  Grading accepts the Moodle or Omnivox "download all submissions" zip, one copy per student.
- **Travaux remis en équipe.** Une copie peut lister les membres d'une équipe (lus par l'IA sur la copie, modifiables
  avant de confirmer) : chacun reçoit la note dans le fichier de notes et dans Résultats. Un devoir Moodle remis en
  groupe arrive une fois, sous le nom du groupe.
  Team submissions: every member of the team gets the grade.
- **Corbeille pour tout ce qu'on supprime, et « Annuler ».** Supprimer une structure d'examen, un document produit,
  une correction, des notes, un échéancier, un calendrier, un quiz, un labo, une simulation ou un modèle de plan de
  cours ne l'efface plus : il va dans la corbeille (`<bibliothèque>/.corbeille/`). Le message qui confirme la
  suppression offre « Annuler » pendant 10 secondes, et la nouvelle page **Corbeille** (menu de gauche) liste tout,
  questions comprises, pour restaurer ou effacer pour de bon. Les éléments sont effacés après 30 jours. Un quiz
  restauré retrouve ses séances dans l'échéancier.
  A trash for everything that gets deleted, with Undo and a Trash page; items are purged after 30 days.

## [3.3.0] - 2026-12-18

Des points partiels selon la démarche dans la correction assistée, et les copies prises au cellulaire page après
page sans revenir au menu.
Partial credit for the steps of the student's work in assisted grading, and phone uploads page after page without
going back to the menu.

### Modifié
- **Copies par cellulaire : page suivante sans revenir au menu.** En HTTPS, le bouton Photo ouvre l'appareil photo
  dans la page : il reste ouvert, un toucher par page, et « Envoyer » part de là pour passer à l'étudiant suivant.
  En HTTP (app de bureau sur le réseau local), après chaque photo un panneau offre « Page suivante » en un toucher,
  « Envoyer la copie » ou « Revoir les pages ».
  Phone upload: take page after page without going back to the menu.

### Ajouté
- **Correction assistée : points partiels selon la démarche.** Une réponse finale juste donne tous les points de la
  partie ; sinon, l'IA repère pendant la lecture les étapes de la démarche faites correctement et chacune donne ses
  points. Les étapes se définissent dans le barème d'une question de la banque ou dans un barème saisi ; sans
  étapes, une démarche par défaut s'applique (40 % compréhension : données, équations ou schéma ; 40 % démarche et
  utilisation des équations ; 20 % réponse et interprétation). À la
  révision, un clic coche ou décoche chaque étape ; les étapes figurent aussi dans le tableau du solutionnaire.
  Assisted grading gives partial credit for the steps of the student's work.

## [3.2.0] - 2026-12-16

Correction assistée d'un examen à partir d'un barème saisi, une grille de correction par travail à remettre d'un
labo, des questions importées complètes et vérifiées du premier coup, la modification d'une question pendant la
création d'un examen, et l'app Windows qui démarre de nouveau.
Assisted grading from a typed grading scheme, a grading grid per lab hand-in, imported questions that come complete
and checked, editing a question while building an exam, and the Windows app starting again.

### Modifié
- **Import de documents : des questions complètes du premier coup.** Le prompt demande maintenant, par défaut, le
  solutionnaire complet de chaque problème en LaTeX (les 5 étapes, chaque résultat en `\Res{formule}{unité}` qui
  suit les valeurs tirées, les tracés demandés en TikZ), avec un exemple complet, les règles des angles et une
  relecture finale. Avec l'IA locale, les questions sont converties d'abord, puis chaque solutionnaire est rédigé
  question par question (des réponses plus courtes, qui ne sont pas coupées).
  Document import asks for the full LaTeX solutionnaire of each problem by default.

### Ajouté
- **Modifier une question pendant la création d'un examen.** Un crayon sur chaque question de l'aperçu (examen,
  devoir, exercices) ouvre l'éditeur par-dessus la page, sans la quitter. À l'enregistrement, la question est
  verrouillée dans l'examen et l'aperçu est refait avec le même numéro de tirage. Une question d'un collègue est
  d'abord copiée dans votre banque ; c'est la copie qui est modifiée et placée dans l'examen.
  Edit a drawn question in place while building an exam.
- **Correction d'un examen sans document produit dans l'application.** Correction assistée → « Examen avec un
  barème » : le professeur entre le barème (questions, parties, valeurs attendues et unités, choix multiples,
  critères à corriger à la main, points) et importe seulement les copies. Lecture par l'IA, calcul de la note,
  révision, notes CSV, envoi vers Notes et sauvegarde comme pour un examen produit. Le barème se modifie après la
  lecture et les copies sont recalculées sans nouvel appel à l'IA.
  Grade an exam the app did not generate: type the grading scheme, import only the students' copies.
- **Une grille de correction par travail à remettre.** Chaque variante de l'encadré « Travail à remettre » d'un
  laboratoire peut avoir sa propre grille et ses fichiers attendus (PDF, Excel, image, texte) : un rapport partiel
  remis en Excel ne se corrige pas comme un rapport complet en PDF. Sans grille propre, la variante garde la grille
  générale du labo. La grille du travail choisi par l'échéancier est imprimée avec le labo et sert de barème au
  devoir Moodle ; la correction assistée et les résultats se choisissent par labo *et* travail à remettre, l'IA
  reçoit la bonne grille et une copie à qui il manque un fichier attendu est signalée.
  Each lab hand-in variant can have its own grading grid and expected file types.
- **Vérification de chaque question importée** : variables déclarées et utilisées, valeur du document dans son
  intervalle, noms des équations, solutionnaire présent, réponses calculées sur des valeurs tirées au hasard dans
  les intervalles (une version impossible est signalée), chaque `\Res` calculé avec les valeurs du document et
  comparé aux équations. Ce qui manque s'affiche sous « À corriger ».
  Each imported question is checked (variables, ranges, equations, drawn values, `\Res` results).
- **Correction automatique par l'IA locale** : après la conversion, chaque question qui ne compile pas, ne se lit
  pas ou est incomplète repart seule vers l'IA avec ce qu'il faut corriger (deux tours au plus) ; une correction
  qui empire la question est écartée. « Copier une demande de correction » inclut aussi ces problèmes.
  The local AI corrects each faulty question on its own, keeping the better version.
- **YAML réparé à la lecture** : tabulations, LaTeX entre guillemets doubles, texte sur une ligne sans `|`, lignes
  d'un bloc mal indentées, réponse coupée ; une question illisible n'empêche plus de lire les autres.
  Malformed AI YAML is repaired; one unreadable question no longer loses the others.

### Corrigé
- **Windows : l'app ne démarrait plus.** Dans l'exécutable sans console, la configuration des journaux plantait ;
  les messages vont maintenant dans `~/exam_app/examgen.log`.
  The Windows app crashed on start (no console); logs now go to `~/exam_app/examgen.log`.

## [3.1.0] - 2026-12-07

Paramètres en sections avec des gabarits LaTeX modifiables pour chaque type de document, la suppression de
questions depuis la Bibliothèque, l'import de plusieurs documents à la fois, et des simulations que l'IA peut
modifier et qu'elle écrit sans inventer l'API de JSXGraph.
Settings in sections with editable LaTeX templates per document type, deleting questions from the library,
multi-document AI import, and simulations the AI can revise and writes without inventing the JSXGraph API.

### Ajouté
- **Paramètres en sections** : un menu (Général, Établissement et cours, Examens, Gabarits, LaTeX et génération,
  Fichiers et sauvegarde, IA locale, Mon compte) remplace la longue page. `?section=` ouvre une section.
  Settings are split into sections with a side menu.
- **Gabarits LaTeX par type de document** (Paramètres › Gabarits) : préambule et page couverture des examens,
  préambule et en-tête des devoirs et des exercices, document complet des laboratoires. Liste des champs
  `<<…>>`, aperçu PDF avec un exemple, retour au gabarit par défaut. Le préambule des devoirs et des exercices
  suit celui des examens tant qu'il n'est pas modifié. Le plan de cours garde ses modèles.
  Editable LaTeX templates for each document type, with a PDF preview and reset to default.
- **Supprimer des questions depuis la Bibliothèque**, sans ouvrir l'éditeur : une icône de corbeille sur chaque
  carte, et un mode « Sélectionner » pour cocher plusieurs questions (ou tout ce que les filtres affichent) et les
  supprimer d'un coup. Chaque question part dans la corbeille avec sa solution et son .yaml ; le message de
  confirmation propose « Annuler » pendant 10 secondes. Une question de la banque intégrée supprimée n'est que la
  copie de l'enseignant : elle ne revient pas toute seule et reste récupérable dans la corbeille. Les questions des
  collègues ne se suppriment pas.
  Delete questions straight from the library: one at a time or several selected at once, to the trash, with undo.
- Import par IA : plusieurs documents à la fois (jusqu'à 10), choisis ensemble ou glissés dans la page. Leurs images
  sont numérotées à la suite ; l'IA locale convertit les documents de questions l'un après l'autre et réunit les
  réponses dans un seul aperçu ; le prompt à copier donne l'ordre des documents joints.
  AI import: several documents at once, converted one after the other into a single preview.
- Import par IA : les figures TikZ s'écrivent directement dans l'énoncé, juste après la marque [Image N], au lieu
  d'un bloc à part (l'ancien bloc `tikz:` reste lu). L'IA locale reçoit les images du document avec le prompt et
  dessine les figures dans la même réponse ; le modèle de vision ne redessine plus que les images oubliées.
  AI import: TikZ figures are written in the question itself; the local AI gets the images with the prompt.
- Import par IA : l'IA définit toujours les variables (avec intervalles) et les équations des réponses, et résout
  elle-même un problème sans réponse. Elle peut inventer ce qui manque, mais le liste sous « invente: » ; la liste
  s'affiche dans l'aperçu d'import et dans l'éditeur jusqu'à l'enregistrement de la question.
  AI import: the AI always defines variables and answer equations, solving the problem itself when needed, and lists
  anything it made up for review.
- **Simulations : « Modifier avec l'IA » et versions précédentes.** Sous l'aperçu d'une simulation, on écrit une
  nouvelle directive (« rends le camion plus gros ») et l'IA modifie le code actuel, en gardant les paramètres et
  les consignes déjà données, au lieu de repartir de zéro. Avant chaque modification ou correction par l'IA, la
  version actuelle est gardée (20 au plus) ; le bouton « Revenir » la restaure. Page interactive et scène manim,
  avec l'IA locale ou par « Copier le prompt ».
  Simulations: revise the current code with an AI instruction, with a history of previous versions to go back to.

### Corrigé
- **Navigation : chaque menu rouvre la dernière page vue.** Un clic sur « Banque de questions » (ou tout autre menu ou
  onglet) ramène à la page et aux filtres laissés là (cours, thème, type, recherche, tri), même après un rechargement.
  Sans choix précédent, les pages s'ouvrent sur un cours qui a un échéancier dans la session en cours, plus jamais sur
  SN3 par défaut. **Importer** passe dans « Créer du matériel » ; un bouton Importer reste dans la banque.
  Navigation: each menu and tab reopens the last page and filters seen there; pages default to a course of the
  current session; Import moves to « Créer du matériel ».
- **Import par IA : plus d'erreur 504.** La conversion par l'IA locale, sa correction et l'aperçu d'une réponse
  collée tournent en arrière-plan ; la page attend le résultat, sans qu'un proxy coupe la requête après une minute.
  AI import no longer times out behind a proxy (504): long imports run as background jobs.
- **Simulations interactives : l'IA n'invente plus l'API de JSXGraph.** Le prompt (création, « Modifier avec
  l'IA », correction) contient un aide-mémoire JSXGraph 1.14 et KaTeX (initBoard retourne le tableau, types
  d'éléments valides, parents corrects, animation sans recréer les objets) et un exemple minimal qui fonctionne,
  ainsi qu'une règle de physique (référentiel du sol, pas de force centrifuge). Avant l'aperçu, l'app détecte les
  appels inventés (`getBoard`, `create('shape')`, `create('arrow', [x1, y1, x2, y2])`, `renderMathInHTML`…) et les
  renvoie à l'IA. Dans l'aperçu, les erreurs JavaScript donnent la ligne du code de la simulation (et non celle de
  la page avec les bibliothèques), une page qui crée des objets à chaque image est signalée, et une page que l'IA
  vient d'écrire ou de modifier lui est renvoyée automatiquement jusqu'à deux fois.
  AI-written JSXGraph pages: an API cheat sheet in the prompt, invented calls caught before the preview, real line
  numbers in preview errors, and up to two automatic repairs.

## [3.0.6] - 2026-12-06

Un solutionnaire pour chaque question importée, l'autocomplétion dans les éditeurs de code, et « Ma banque » qui ne
contient plus que vos propres questions.
A solutionnaire for every imported question, autocompletion in code editors, and « Ma banque » holds only your own
questions again.

### Ajouté
- **Import : un solutionnaire pour chaque question.** L'IA écrit l'équation de chaque réponse (`answers` avec
  `find` et `equation`, et `constants` pour les valeurs fixes) ; sans solution rédigée dans le document,
  l'application en tire le solutionnaire en cinq étapes (variables connues, équation, isolation, résolution
  numérique, réponse), recalculé pour chaque version. Une solution du document reste la solution, avec `\Res`.
  À l'étape 3, un badge indique le solutionnaire (automatique ou rédigé) ou son absence.
  Imported questions get a five-step solutionnaire computed for every version.
- **Autocomplétion dans les éditeurs de code.** Les éditeurs LaTeX (énoncé, solution, labos, page de garde…)
  proposent les commandes courantes, les macros de l'app (`\v{…}`, `\vsi`, `\Res`, `\Val`, `\qty`…), les
  environnements, les options TikZ, les fonctions de `\fpeval` et, après `\v{`, les variables de la question.
  Les scènes manim proposent les classes, animations, couleurs et fonctions numpy de manim ainsi que les
  paramètres de la simulation ; les pages `sim.html`, les outils `U.*`, le canvas, `Math.*` et `p.*`.
  Suggestions statiques, sans IA. Code editors now autocomplete LaTeX/TikZ, manim and simulation code.

### Modifié
- **IA locale : Qwen 3.5 par défaut, un seul modèle pour tout.** Les nouvelles bibliothèques utilisent
  `qwen3.5:9b` pour la vision et le texte (lecture des copies, rapports, imports, figures TikZ, simulations) :
  plus de changement de modèle dans la carte graphique entre deux tâches. Paramètres propose une
  **Configuration conseillée** par carte graphique (`qwen3.5:4b`, `qwen3.5:9b`, `qwen3.6:27b`, anciens Qwen 2.5)
  et un bouton **Passer à qwen3.5:9b** quand les anciens modèles sont configurés ; les réglages existants ne
  changent pas tout seuls. Le mode « réflexion » des modèles Qwen 3+ est désactivé (`think: false`), et un bloc
  `<think>` laissé dans la réponse est retiré avant de lire le JSON ou le YAML.
  Local AI now defaults to one multimodal model (qwen3.5:9b), with hardware presets; thinking is turned off.

### Corrigé
- **« Ma banque » ne contient plus les questions de la banque intégrée.** Une bibliothèque copiée par une version
  antérieure de l'app (installation de bureau, `/data` du serveur, ou compte alimenté par la synchronisation du
  poste) gardait les anciennes versions des questions fournies : comme elles différaient de la banque actuelle,
  elles apparaissaient dans « Ma banque » (682 questions pour une bibliothèque d'avant les sous-thèmes). À
  l'ouverture de la bibliothèque, chaque copie restée intacte est maintenant mise à jour vers la version actuelle et
  revient dans la banque intégrée ; l'ancienne version reste dans l'historique de la question. Une question que
  l'enseignant a modifiée reste dans « Ma banque », inchangée. Les fins de ligne Windows ne comptent plus comme une
  modification. `tools/starter_history.py` liste toutes les versions publiées de la banque.
  Untouched copies of older starter questions are upgraded and go back to the integrated bank.

## [3.0.5] - 2026-12-06

Importer des documents donne maintenant des questions comme celles de la banque : données en variables avec leur
plage, réponses calculées et figures en TikZ.
Imported documents now give bank-style questions: randomized variables, computed answers and TikZ figures.

### Ajouté
- **Import : figures redessinées en TikZ.** Les schémas utilisés par les questions importées sont redessinés en
  TikZ (bloc `tikz:` de la réponse) : l'autre IA les écrit à partir du document joint, et avec l'IA locale c'est
  son modèle de vision qui dessine chaque image. Un dessin qui ne compile pas reprend l'image du document, et
  l'enseignant peut choisir l'image ou le TikZ pour chaque question à l'étape 3.
  Imported figures are redrawn in TikZ, with the document's image as fallback.
- **Import : les données deviennent des variables avec leur plage.** Les valeurs avec une unité d'un problème
  importé (`\qty{2,5}{m}`, « 440 Hz »…) deviennent des variables `\v{…}` tirées dans une plage autour de la valeur
  du document, même sans IA. L'IA (locale ou autre) est aussi invitée à écrire les variables et les formules des
  réponses (`answers`), calculées avec les valeurs tirées. À l'étape 3, chaque question montre ses variables :
  plages modifiables, « Garder fixe » pour une valeur à ne pas changer, et les réponses avec les valeurs du document.
  Imported problems: values with a unit become randomized variables with a range; editable in the preview.

## [3.0.4] - 2026-12-06

Corrections pour le mode Vidéo et la banque de questions dans Docker, et pour l'app Linux sur Fedora.
La version 3.0.3 publiée plus tôt contenait le même code que 3.0.2 (elle affichait « 3.0.2 ») : passez à 3.0.4.
Fixes for Video mode and the question bank in Docker, and for the Linux app on Fedora. Release 3.0.3 shipped the
same code as 3.0.2; update to 3.0.4.

### Corrigé
- **App Linux : fenêtre vide sur Fedora / Ultramarine** (`EGL not available`, `CXXABI_1.3.15 not found`).
  L'AppImage n'embarque plus `libstdc++`, `libgcc_s`, `libgbm`, `libva`, les `libxcb-*`, `libX11`, zlib, zstd et
  expat de la machine de build : celles du système sont utilisées, et les pilotes graphiques récents se chargent.
  Si OpenGL reste indisponible, l'app passe d'elle-même au rendu logiciel au lieu d'afficher une fenêtre vide ;
  `examgen --software` (ou `EXAMGEN_RENDER=software`) le force. Linux: blank window on Fedora fixed, with an
  automatic software-rendering fallback.
- **Mode Vidéo (manim) : « Le service isolé est injoignable : Name or service not known »**. Sur un serveur avec
  comptes, la vidéo n'est jamais rendue à côté des données : quand le conteneur `isolation` ne répond pas, le mode
  Vidéo l'indique tout de suite avec les commandes à lancer (`docker compose up -d`, `docker compose ps`,
  `docker compose logs isolation`) et l'IA n'essaie plus de « corriger » une scène qui n'a rien d'erroné. Sur l'app
  de bureau ou un serveur sans comptes, la vidéo est alors rendue localement, avec la même vérification du code.
  Même repli pour les conversions LibreOffice.
- `docker-compose.yml` : démarrer `examgen` démarre aussi `isolation`, et ce dernier demande 1 processeur par défaut
  (`EXAMGEN_ISOLATION_CPUS`) : Docker refusait de le lancer sur un serveur qui en a moins de 2.
- **Banque de questions vide (erreur 500 sur /api/questions et /api/sources) dans l'image Docker** : la recherche
  de la banque de départ plantait quand l'app est installée dans `/app` (IndexError).

## [3.0.2] - 2026-12-06

### Ajouté
- **Import de documents Word et PDF** : les images du document (.docx, .pdf) suivent les questions qui les
  utilisent et deviennent des figures de la banque ; les dessins WMF/EMF (souvent MathType) passent par LibreOffice
  quand il est là.
- Les **équations Word** (éditeur d'équations, OMML) arrivent en LaTeX : fractions, exposants, indices, racines,
  sommes, intégrales, parenthèses, vecteurs, matrices.
- **Chaque question importée est compilée** à « Lire la réponse » : aperçu PDF de la question telle qu'elle sera
  imprimée, ou l'erreur expliquée en français (les détails techniques sont repliés). Une question qui ne compile pas
  est laissée de côté, et un bouton la fait corriger par l'IA locale ou copie une demande de correction pour une
  autre IA.

### Documentation

- Captures d'écran du README reprises avec l'interface de la version 3.0 (menu en cinq sections, onglets
  *Créer du matériel* et *Évaluer*, échéancier en couleurs) et nouvelle capture des simulations.
  README screenshots retaken with the v3.0 interface, plus a new simulations screenshot.

## [3.0.1] - 2026-12-06

Mise à jour de sécurité, recommandée pour tous. Sur un serveur Docker, récupérez aussi le nouveau
`docker-compose.yml` (service `isolation`).
Security update, recommended for everyone. Docker servers: also download the new `docker-compose.yml`.

### Sécurité / Security
- **Code et documents non fiables isolés sur le serveur web** : les scènes manim (du code Python) et les conversions
  LibreOffice des documents téléversés (.pptx, .odp, .doc, .odt) ne s'exécutent plus dans le conteneur de
  l'application, qui voit les banques de tous les enseignants. Le nouveau service `isolation` de `docker-compose.yml`
  s'en charge sans réseau, sans données, en lecture seule et avec des limites de mémoire, de processeur et de
  processus. **Mise à jour :** récupérez le nouveau `docker-compose.yml`, sinon le mode Vidéo est indisponible et
  les diapositives se téléversent en PDF. L'app de bureau traite toujours tout localement.
  manim scenes and LibreOffice conversions now run in an isolated `isolation` compose service (no network, no data,
  read-only, resource limits); update your `docker-compose.yml`.
- **Les liens élèves expirent** après la dernière date de l'échéancier (examens finaux compris) ; la date fait
  partie de la signature. Les liens déjà distribués (sans date) continuent de fonctionner : supprimez
  `.slides-secret` pour les annuler. Student links now expire after the échéancier's last date.
- App de bureau : un lien cliqué n'ouvre plus qu'une page web, un courriel ou un fichier de la bibliothèque
  (plus de `file://` ailleurs, `smb://`, etc.). Desktop: links only open web pages, e-mail or library files.
- Exports CSV (notes, Omnivox, correction) : une cellule qui commence par `=`, `+`, `-` ou `@` (sauf un nombre)
  reçoit une apostrophe pour ne pas s'exécuter comme formule dans Excel. CSV exports are protected against formulas.
- Le champ `solution.file` d'une question n'accepte plus qu'un nom de fichier : un chemin (`../`, absolu) permettait
  de lire, d'écraser ou d'effacer des fichiers hors de la banque (celle d'un collègue, la clé des liens signés).
  `solution.file` is a file name only: a path let a question read, overwrite or delete files outside the bank.
- Serveur web : les réglages cachés `manim_path` et `libreoffice_path` sont ignorés (ils pouvaient nommer n'importe
  quel programme du serveur). The server ignores `manim_path` / `libreoffice_path` (they could name any program).
- Les figures et le logo SVG ne peuvent plus s'ouvrir comme une page qui exécute du script (types d'images seulement,
  CSP `sandbox`, le reste en téléchargement). Figures and the SVG logo can no longer run scripts on the app's origin.
- App de bureau : l'API locale refuse un nom d'hôte autre que 127.0.0.1 / localhost (attaque par *DNS rebinding*).
  Desktop app: the local API refuses foreign Host headers (DNS rebinding).
- Archives de synchronisation et .docx : taille décompressée plafonnée (bombes ZIP). Zip-bomb limits.
- Expressions des questions : une puissance entière démesurée (`9**9**9`) est refusée au lieu de bloquer le serveur.
  Huge integer powers in expressions are refused instead of freezing the server.

## [3.0.0] - 2026-12-06

Version majeure : menu regroupé sous *Créer du matériel*, simulations, devoirs et exercices, trois banques de
questions, import de documents, thèmes et logo du cégep, app de bureau synchronisée avec le serveur. Elle reprend
aussi les ajouts publiés dans les versions 2.1.4 et 2.1.5 (sous-thèmes).
Major release: grouped menu, simulations, homework and exercises, three question banks, document import, themes and
cégep logo, desktop app synced with the server. Also includes what shipped in 2.1.4 and 2.1.5 (subtopics).

### Ajouté / Added
- **Simulations** (*Créer du matériel › Simulation*) : décrivez une situation (ou importez une question de la banque)
  et l'IA locale (Ollama) écrit soit une **page interactive** (Canvas / JSXGraph, KaTeX, curseurs, valeurs en unités SI,
  Lecture/Pause/Réinitialiser, aucune ressource externe), soit une **vidéo manim** (scène `SimScene` de 8 à 18 s).
  Le code est vérifié avant d'être gardé (liens CDN remplacés par les copies locales de `vendor/`, imports permis
  seulement manim/numpy/scipy/math, rendu brouillon 480p en 45 s au plus) et l'IA corrige elle-même jusqu'à deux fois ;
  une erreur JavaScript dans l'aperçu propose « Corriger avec l'IA ». Brouillon 480p, puis « Rendre en HD (1080p) »
  dans une file (deux rendus à la fois). Tiroir de code avec « Tester / Recompiler ». Huit modèles sans IA pour
  démarrer. Lien élève signé avec une CSP stricte. Les simulations se joignent aux séances de l'échéancier : lien dans
  le calendrier .ics des élèves et page ou vidéo intégrée à la semaine dans la sauvegarde Moodle. Enregistrées dans
  `simulations/<cours>/<nom>/` (`sim.yaml`, `sim.html`, `scene.py`, `preview.mp4`, `final.mp4`). L'image Docker
  inclut manim et ffmpeg (`WITH_MANIM=0` pour s'en passer).
  AI-generated interactive (Canvas/JSXGraph) or manim video simulations, validated and self-repaired, attachable to
  calendar sessions and exported to Moodle.
- **Menu regroupé** : cinq entrées au lieu de douze (*Mes cours*, *Planifier*, *Créer du matériel*, *Évaluer*,
  *Banque de questions*), chacune avec ses onglets en haut de l'écran. *Créer du matériel* : Examen, Quiz, Labo,
  Devoir, Simulation, Exercices. Les anciennes
  adresses fonctionnent toujours.
  The menu now has five sections with tabs instead of twelve entries.
- **Devoirs et exercices supplémentaires** tirés de la banque comme un examen. Le devoir et les
  exercices : une seule version, un en-tête simple (cours, titre, date de remise), les questions à la suite sans saut
  de page ni espace pour répondre (les lignes « Justification » deviennent « Justifiez votre réponse »), sans points,
  et leur solutionnaire. Leurs structures sont gardées à part (`exams/<cours>/devoir_<n>.yaml`, `exercices_<n>.yaml`).
  Homework and extra exercises from the question bank.
- **Trois banques de questions** : la *banque intégrée* (les questions fournies, inchangées, dont une partie rédigée
  avec l'aide d'une IA), *ma banque* (les questions créées, importées ou modifiées : une question intégrée modifiée
  devient la vôtre) et la *banque des collègues* (questions partagées, avec un filtre par enseignant). L'examen, le
  devoir et les quiz choisissent leurs banques dans trois cases ; la Bibliothèque a un onglet par banque.
  Three question banks (integrated, mine, colleagues') to draw from and browse.
- **Importer des documents** (*Banque de questions → Importer*, et un lien dans Labos, Échéancier et Plan de cours) :
  un .pdf, .docx, .doc ou .odt devient des questions, un labo, un échéancier ou un plan de cours. Avec l'IA locale
  (serveur Ollama de *Correction assistée*) ou, toujours offert, en copiant un prompt pour ChatGPT, Claude, Copilot
  ou Gemini et en collant sa réponse. Tout passe par un aperçu ; les questions importées arrivent « à vérifier ».
  Import .pdf/.docx/.doc documents with a local AI or any AI through a copied prompt.
- **Échéancier : labos pas chaque semaine.** Nouveau placement « Dans l'ordre » (par défaut pour un nouvel
  échéancier) : les séances gardent leur ordre, le type d'une période devient son local, un labo ne va que dans un
  local de labo et la théorie va partout. La durée d'un labo de la banque sert seulement à avertir quand il ne tient
  pas dans sa période (un labo de 2 h dans une période de 1 h 30). Les échéanciers existants gardent leur placement.
  Labs are no longer assumed weekly: séances keep their order, labs go to lab rooms only, lab length is checked.
- **Apparence** : chaque enseignant choisit sa couleur (*Paramètres → Apparence*). L'administrateur (ou l'app de
  bureau) règle l'*Identité du cégep* : nom et logo dans le menu et sur la connexion, couleur et mode par défaut, et
  le texte d'accueil de la page de connexion, qui décrit maintenant l'application.
  Per-user color theme; admin default theme, cégep logo and sign-in welcome text.
- **App de bureau reliée au serveur du cégep** (*Paramètres → Serveur du cégep*) : connexion avec son compte de la
  version web ; le travail est gardé sur l'ordinateur et sur le serveur (synchronisation dans les deux sens, à la
  demande ou toutes les 15 minutes, sans jamais rien effacer ; la version la plus récente l'emporte et l'autre reste
  dans l'historique), et les questions que les collègues partagent forment la banque des collègues hors ligne. Dans
  la version web, *Paramètres → Ma sauvegarde* télécharge tout son travail en .zip.
  The desktop app can sign in to the cégep's server to sync both ways and receive colleagues' shared questions.
- **Sous-thèmes** : les grands thèmes des banques sont découpés en sous-thèmes (ex. *Optique géométrique* →
  Réflexion et miroirs plans, Miroirs courbes, Réfraction, Réflexion totale interne, Lentilles). 44 thèmes sur 73
  sont découpés et leurs 682 questions ont reçu un sous-thème ; les petits thèmes déjà précis restent entiers.
  Dans *Générer un examen → Structure*, choisissez un thème comme avant (tout le thème), puis au besoin un ou
  plusieurs sous-thèmes (avec le nombre de questions de chacun). Dans le quiz, *Ajouter des questions → Toute la
  banque* se filtre par thème et sous-thème ; la Bibliothèque aussi, et elle regroupe les questions par sous-thème.
  Le sous-thème se change dans l'éditeur de question (champ facultatif). Dans le fichier d'examen, une case
  s'écrit `Optique_geometrique/Miroirs courbes`.
  Topics are split into optional subtopics, selectable in the exam structure, the quiz question picker and the
  library; the whole topic can still be chosen.
- **Banque enrichie pour les sous-thèmes** : MRU et MRUA sont maintenant deux sous-thèmes distincts (SN1 et Sec. 5),
  et 395 nouvelles questions (206 conceptuelles, 189 à développement avec solution en 5 étapes) donnent à chacun des
  128 sous-thèmes au moins 4 questions conceptuelles et 4 à développement. Toutes compilent (3 tirages).
  MRU and MRUA are separate subtopics; 395 new questions give every subtopic at least 4 conceptual and 4 development questions.
- **Code de couleur de l'échéancier** : chaque séance prend une couleur selon son type (théorie, laboratoire,
  examen, quiz, autre évaluation, révision, congé). Le type est trouvé d'après le texte de la séance (« Examen 1 »,
  « Laboratoire 3 », « Révision »…) et se change dans *Séances → Couleur dans l'échéancier*. Les couleurs se
  modifient dans *Horaire → Code de couleur*. L'aperçu, le PDF de l'échéancier (avec une légende) et les catégories
  du fichier agenda (.ics) suivent le même code.
  Échéancier rows are color-coded by séance type (auto-detected, editable), with custom colors and a legend in the PDF.
- **Sauvegarde des notes et corrections** : *Paramètres → Sauvegarde des notes et corrections*. Les notes
  (`.resultats/`) et la Correction assistée (`.correction/` : lectures de l'IA, corrections et commentaires confirmés,
  exemples gardés pour les modèles) restent hors de Git ; un bouton les télécharge maintenant dans un .zip, avec ou
  sans les copies numérisées. Dans l'application de bureau, des **sauvegardes automatiques** vont dans un dossier au
  choix (clé USB, OneDrive, Dropbox…) chaque heure, aux 4 h ou chaque jour si quelque chose a changé, en gardant les
  N plus récentes. **Restaurer** : ajouter ce qui manque, ou tout remplacer (une copie de l'état actuel est faite
  avant).
  Back up the marks and AI corrections (kept out of Git) as a zip, with automatic backups to a chosen folder and a
  restore (merge or replace).
- **Reprise pour des élèves précis** : dans *Générer un examen → Reprise*, choisissez les élèves qui la font (liste
  tirée de la Saisie des notes, absents en premier, ou nom tapé). Les questions que chacun a déjà eues dans ce cours,
  dans la version qu'il a écrite de chaque examen corrigé (même une autre session, pour un élève qui reprend le cours),
  sont écartées, en plus de celles de l'examen régulier. Si la banque manque de questions, une question de l'examen
  régulier revient avant une question déjà vue, et un avertissement nomme l'élève.
  Make-up exams can target chosen students and avoid every question each one already wrote in the course.
- **Export pour Omnivox (Léa)** : *Saisie des notes → Exporter pour Omnivox* produit un CSV « No de DA ; Nom ;
  Prénom ; Groupe ; Note » par groupe ou pour tous, en pourcentage, en points, sur 20 ou sur 10, avec la virgule
  décimale ; les absents restent vides ou « ABS ». Une nouvelle colonne **No de DA** dans la grille des notes
  (reconnue aussi au collage depuis Excel et dans le gabarit CSV) relie chaque note à l'étudiant.
  Grade export for Omnivox / Léa, and a student-number (DA) column in the marks grid.
- **Avis de nouvelle version** : quand une version plus récente est publiée sur GitHub, une petite carte le signale
  dans le coin de l'écran, avec un lien pour la télécharger. « Plus tard » la cache jusqu'à la version suivante. Hors
  ligne, rien ne s'affiche. Sur un serveur partagé, seul l'administrateur la voit. `EXAMGEN_NO_UPDATE_CHECK=1`
  désactive la vérification.
  A corner card announces a newer GitHub release with a download link; dismissible, silent offline.

### Corrigé / Fixed
- **Revue des banques 203-SN2-RE, 203-SN3-RE et des ajouts de la 2.1.2** (641 questions) : 25 questions corrigées,
  dont 3 erreurs de physique ou de corrigé (pce_electron_entre_plaques, rr_miroirs_angle, mc_satellite_ellipse),
  un doublon réécrit et 20 plages de valeurs irréalistes. Détails dans `docs/review_SN2_SN3.md`.
  Review of the SN2, SN3 and 2.1.2 question banks: 25 questions fixed.

## [2.1.3] - 2026-11-30

### Ajouté / Added
- **Dossier de sauvegarde au choix** (application de bureau) : *Paramètres → Dossier de sauvegarde* choisit où vont
  les examens, échéanciers, labos, quiz et sauvegardes Moodle, et peut y déplacer les fichiers existants.
  The output folder can be changed in Settings (desktop app), optionally moving existing files.
- **Statut des sujets selon le devis ministériel : DM, C, NE**. Chaque sujet de la banque se marque *DM* (devis
  ministériel, obligatoire), *C* (au choix) ou *NE* (non enseigné), par cours, depuis *Questions → DM / C / NE* ou
  l'écran d'examen. Un cours qui pige dans la banque d'un autre en reprend les statuts. Les cours 203-SN1-RE,
  203-SN2-RE et 203-SN3-RE arrivent déjà marqués selon le devis de Sciences de la nature (200.B1, compétences 0P01,
  0P02, 0P03) : DM pour les sujets que le devis nomme, C pour les autres.
  Topics of the bank can be tagged DM (mandatory), C (optional) or NE (not taught), per course.
- **Sujets proposés à la création d'un examen** : un nouvel examen part des sujets que l'échéancier enseigne depuis
  l'examen précédent (tout le cours pour l'examen final), sans les sujets NE. Le bouton *Proposer la structure à
  partir de ces sujets* refait la proposition; tout reste modifiable. Les sujets sont reconnus dans le texte des
  séances (« Section 1.13 : effet Doppler sonore » → Effet Doppler).
  New exams start from the topics taught since the previous exam, read from the échéancier.
- **Avertissements du devis** sur l'écran d'examen : les sujets obligatoires (DM) pas encore évalués pendant la
  session (d'après les examens exportés), et un avertissement quand l'examen pige dans un sujet non enseigné (NE),
  aussi affiché à la génération pour chaque question concernée.
  Warnings for mandatory topics not yet evaluated this session, and for questions drawn from a topic not taught.

### Modifié / Changed
- **Dossier de chaque cours : `Cours/Session/Prénom`** (ex. `203-NYC-05/A26/Jo/`) au lieu de
  `Enseignant/Session/Cours`. L'ancienne organisation reste au choix dans les Paramètres, et le bouton
  *Réorganiser les dossiers existants* déplace les dossiers déjà créés. Course folders are now course/session/first name.

## [2.1.2] - 2026-11-30

### Ajouté / Added
- **Modèles de plan de cours par cégep** : un écran *Plan de cours → Gérer les modèles* règle le logo (au-dessus, à
  gauche ou dans l'en-tête), le cégep et le département, la couleur, le bloc titre (centré, à gauche, bandeau), les
  renseignements en ligne ou en tableau, la taille du texte, les marges, l'en-tête et le pied de page (`{cours}`,
  `{session}`, `{page}`, `{pages}`…), l'ordre et l'affichage des sections, les textes obligatoires du cégep (PIEA…) et
  des blocs LaTeX. Aperçu PDF avant d'enregistrer, modèle par défaut, choix du modèle par cours, export et import en
  un fichier JSON (logo compris). Le modèle de base reproduit le plan de cours d'avant.
  One editable plan de cours template per cégep, picked per course, shared as one JSON file.
- **Banque de questions alignée sur les programmes ministériels** : 11 nouvelles sections, 12 questions chacune
  (6 conceptuelles, 6 à développement avec valeurs aléatoires et solution en cinq étapes), 132 questions en tout.
  - 203-SN1-RE (devis 200.B1, compétence 0P01) : Moment cinétique, Centre de masse.
  - 203-SN2-RE (0P02) : Particules chargées dans un champ électrique, Loi de Gauss.
  - 203-SN3-RE (0P03) : Polarisation, Conduction thermique, Forçage radiatif.
  - MAN-SEC4 (PFEQ ST/STE) : Terre et espace, Ingénierie mécanique.
  - MAN-SEC5 (PFEQ Physique) : Loi de Hooke, Plan incliné.
  New sections from the ministry programs, 132 questions.
- **Sections couramment enseignées au cégep, hors devis** : 9 nouvelles sections, 12 questions chacune, 108 questions en tout.
  - 203-SN1-RE : Gravitation universelle et orbites, Mouvement relatif.
  - 203-SN2-RE : Circuits RL et LC, Courant alternatif et circuits RLC.
  - 203-SN3-RE : Réflexion et réfraction, Miroirs et lentilles, Énergie et quantité de mouvement relativistes,
    Modèle de Bohr, Dualité onde-particule.
  Commonly taught college topics not named in the program, 108 questions.

## [2.1.1] - 2026-11-29

### Ajouté / Added
- **Saisie des notes** : les notes de chaque examen produit (régulier ou reprise) et de chaque laboratoire, par partie
  de question ou par critère, avec groupe, professeur et version ; collage depuis Excel / CSV, gabarit CSV. Les copies
  confirmées dans la Correction assistée y sont versées automatiquement et survivent à la suppression de la correction.
  Stockées dans `<bibliothèque>/.resultats/`, hors de Git.
- **Statistiques** : tableau de bord filtrable (cours, session, professeur, groupe, type, évaluation) : moyennes,
  médianes, taux de réussite, répartition, comparaison par professeur / session / cours / groupe, tendances par session,
  écart entre versions, α de Cronbach, réussite et discrimination par question et par partie, réussite par thème, par
  type de question et par critère de laboratoire, étudiants à suivre.
- **Copies envoyées depuis un téléphone** (Correction assistée) : un code QR sur « Nouvelle correction » ouvre
  l'appareil photo du téléphone ; chaque copie photographiée arrive dans l'application en un PDF, sans passer par la
  galerie (lien valide 30 minutes). Guide d'installation d'Ollama pour Windows, macOS et Linux et configurations
  conseillées dans `docs/correction_ia.md`. Send copies from a phone through a QR code; Ollama install guide.
- **Correction assistée** (IA locale avec Ollama, rien n'est envoyé sur Internet) : lit les copies numérisées ou
  photographiées (nom, version, réponse finale de chaque partie) et l'application compare chaque réponse à la clé de la
  version de l'étudiant, avec une tolérance ; les lectures douteuses, unités différentes, préfixes oubliés et erreurs de
  signe sont signalés. Pour les rapports de laboratoire, l'IA propose des points et des commentaires selon la grille.
  L'enseignant confirme chaque copie. Désactivée tant qu'aucun serveur Ollama n'est entré dans Paramètres (application
  web : variable `EXAMGEN_OLLAMA_URL`). Guide : `docs/correction_ia.md`.
  Assisted grading with a local AI (Ollama): reads scanned copies, the app checks answers against each version's key;
  lab report scoring suggestions from the grading grid; the teacher confirms every copy.
- **Diapositives de chaque cours** (écran Échéancier, « Ajouter les diapositives » sous chaque séance) : téléversez le
  PowerPoint (.pptx, .ppt, .odp, .key) d'une séance ; l'application le convertit en PDF avec LibreOffice. Sans
  LibreOffice (ou si la conversion échoue), téléversez le PDF vous-même. Les fichiers vont dans `slides/<cours>/` de la
  banque : ils suivent le cours dans un fichier .cours, le partage avec des collègues et la duplication pour la session
  suivante, et un nouveau fichier du même nom remplace l'ancien sans changer les liens. **Enseignant** (l'application,
  l'agenda .ics enseignant, le PDF de l'échéancier en version enseignant) : lien vers le PowerPoint. **Étudiants** (le
  PDF de l'échéancier, l'agenda .ics étudiants, le cours Moodle) : lien vers le PDF seulement, par une adresse publique
  signée (sans compte ; le PowerPoint n'est jamais public). Dans Moodle, chaque PDF est déposé dans la semaine de son
  cours. Sur un serveur, `EXAMGEN_PUBLIC_URL` donne l'adresse que les étudiants utilisent ; l'application de bureau
  ne met pas de lien étudiant (adresse locale), les PDF passent par Moodle. Class slides: upload a PowerPoint per
  session, auto-converted to PDF (or upload the PDF); teacher views link the PowerPoint, student outputs the PDF.

## [2.1.0] - 2026-11-29

### Ajouté / Added
- **Numéro de tirage** (écran Générer) : le numéro qui décide des questions et des valeurs est affiché en gros, se
  copie en un clic et s'explique sans jargon (« même numéro = même examen »). Il est imprimé sur les solutionnaires et
  la clé de correction ; un champ permet de le retaper pour refaire un examen. Numéros à six chiffres.
  Dans Examens produits, le bouton **Refaire** rouvre un examen avec son numéro et tous ses réglages.
  Visible, explained draw number (seed); « Refaire » reopens an exported exam with all its settings.
- **Clé de correction** : une page avec les réponses finales (unités, chiffres significatifs) et les lettres des
  questions à choix, toutes les versions côte à côte. One-page answer key with every version side by side.
- **Barème par partie** : points par sous-question (a, b, c…) avec critères de correction, saisis dans l'éditeur
  (« Répartir sur les sous-questions »), imprimés sous la question, dans le solutionnaire et la clé ; mis à
  l'échelle si l'examen donne d'autres points. Points per part with grading notes.
- **Examen de reprise** : une version qui n'utilise aucune question de l'examen régulier exporté pour la session
  (fichiers « …_reprise.pdf »). Make-up exam with none of the regular exam's questions.
- **Aide-mémoire** : feuille de formules LaTeX par cours (ou par examen) imprimée à la fin de la copie ; éditeur avec
  aperçu dans l'écran Générer ; aide-mémoires de départ pour 203-SN1-RE, 203-SN2-RE et 203-SN3-RE (`formulas/`).
  Formula sheets per course or exam, appended to every copy.
- **Pied de page** sur chaque page : cours, examen, version et « Page 3 de 7 ». Footer with version and page number.
- **Fichier d'impression** : un seul PDF avec les versions en alternance (v1, v2, v3, v1…) pour le nombre de copies
  voulu ; en recto verso, chaque copie commence sur une nouvelle feuille. Print-ready bundle.
- **Copies adaptées** (services adaptés) : même version avec temps supplémentaire (durée imprimée), texte plus gros,
  police sans empattement, interligne, une question par page ; réglages de départ dans Paramètres. Adapted copies.
- **Plan de cours** (nouvel écran) : programme, pondération, enseignants et disponibilités, présentation, compétence et
  ses éléments, évaluations et pondérations (proposées d'après l'échéancier), calendrier par semaine, matériel et
  politiques ; PDF daté d'après l'échéancier choisi (`plans_de_cours/<cours>.yaml`). Course outline generator.
- **Compétences** : chaque thème de la banque se relie aux éléments de la compétence ; l'écran Générer montre la part
  de l'examen qui porte sur chaque élément et signale un élément absent de l'examen final. Competency coverage.
- **Grille d'évaluation des laboratoires** : critères et points, imprimés avec le labo (ou à `\GrilleEvaluation`) et
  ajoutés au devoir Moodle, noté sur le total de la grille. Lab grading grids.
- **Historique et corbeille de la banque** : chaque enregistrement d'une question garde la version précédente (30
  dernières, bouton Historique de l'éditeur) ; une question supprimée ou renommée va dans la corbeille (Bibliothèque),
  d'où on la remet dans la banque. Question history and trash.

### Modifié / Changed
- **Accueil « Mes cours »** : l'application s'ouvre sur les étapes d'une session (échéancier, plan de cours,
  laboratoires, quiz, examens, cours Moodle) et une carte par cours avec son échéancier, ses labos, ses quiz, ses
  examens et sa banque de questions ; chaque ligne ouvre l'écran sur ce cours. Home screen with one card per course.
- **Menu regroupé** selon la session : Planifier (Échéancier, Plan de cours), Contenu (Laboratoires, Quiz),
  Évaluations (Générer un examen, Examens produits), Banque de questions (Questions, Nouvelle question).
  L'écran Générer passe à l'adresse `#/examens`. Menu grouped by semester steps.
- **CourseGen** : nouveau nom affiché dans l'application (menu, connexion, onglet, fenêtre de bureau) et dans le README,
  avec de nouvelles captures d'écran. Les installateurs, la commande `examgen` et l'image Docker gardent leur nom.
  The app is now called CourseGen; installers, CLI and Docker image keep their names.

## [2.0.0] - 2026-11-29

Cours complet : échéancier, laboratoires, quiz et cours Moodle.
Whole semester course builder: schedule, labs, quizzes and Moodle course.

### Ajouté / Added
- **Agenda (.ics)** (bouton « Agenda » de l'écran Échéancier) : l'échéancier de chaque groupe dans un fichier à
  importer dans Google Agenda, Apple Calendrier, Outlook ou Moodle. Une heure de début par période de l'horaire
  (« lundi 13 h, 3 h ») donne des événements à l'heure du cours, avec le local, à l'heure du Québec ; sans heure, des
  événements « toute la journée ». Chaque séance porte les notions, l'activité, le travail à remettre (labos compris)
  et, pour un examen, la matière couverte depuis l'examen précédent ; remises et fermetures de quiz ont leurs propres
  événements. Deux versions : **étudiants** (ce qui est sur l'échéancier imprimé, à partager avec le groupe) et
  **enseignant** (en plus : l'examen du générateur, le labo de la banque et sa variante de remise, le quiz de
  préparation). Réimporter un fichier à jour met à jour les mêmes événements. L'export Moodle (.mbz) ajoute la version
  étudiants en tête de cours (option). Calendar file per group, timed classes, student and teacher versions, in the
  Moodle backup.
- **Plusieurs groupes par cours** (écran Échéancier) : un même échéancier sert à tous les groupes d'un cours
  (ex. 3 groupes de SN1). Les séances, notions, labos, examens et quiz sont communs ; chaque groupe a son horaire de
  la semaine (jours, durée, local), ses propres jours sans cours au besoin, et donc ses propres dates. Un sélecteur de
  groupe montre l'échéancier, le PDF, les labos (date de remise) et le calendrier .ics de chaque groupe ; un
  avertissement signale le groupe à qui il manque des périodes. Les quiz se datent pour chaque groupe et l'export
  Moodle donne les dates de chaque groupe (dérogations de groupe dans Moodle). Les fichiers d'un seul groupe gardent
  leur format ; un fichier à plusieurs groupes utilise `groups:`.
  Several groups per course: shared sessions, per-group weekly schedule and dates; per-group quiz dates in the Moodle export.
- **Dossier du cours** : créer un échéancier crée le dossier `Enseignant/Session/Cours/` (ex. `Jo/A26/203-SN3-RE/`)
  dans le dossier des examens produits, avec `Examens`, `Echeancier`, `Laboratoires`, `Quiz` et `Moodle`, partagé par
  tous les groupes du cours. Les examens d'un cours qui a un échéancier pour cette session s'y enregistrent (les anciens
  examens restent visibles), tout comme le fichier `.cours` et la sauvegarde Moodle de l'application de bureau. Champ
  « Enseignant » de l'échéancier (par défaut, le professeur par défaut des Paramètres) ; bouton « Dossier ».
  Course folder Teacher/Session/Course/ made with the échéancier and shared by its groups; exams are saved in it.
- **Plusieurs professeurs par examen** (écran Générer) : choisissez un ou plusieurs professeurs ; tous les noms
  s'impriment sur la page couverture (« Professeurs : A, B et C »). Le choix est retenu par cours dans le navigateur.
  Le mot au pluriel se règle dans Paramètres > Page couverture. En ligne de commande, répétez `--professor`.
  Several teachers per exam, all printed on the cover page.
- **Cours Moodle** (bouton « Moodle » de l'écran Échéancier) : tout le cours dans une sauvegarde Moodle (`.mbz`) à
  restaurer (Administration du cours › Restauration). Une section par semaine, « Semaine 3 (31 août – 4 septembre) »,
  avec les séances de la semaine (date, période, local, notions, activité) et un encadré « À faire » (quiz à faire,
  travaux à remettre avec la date et l'heure limites, examens) ; l'échéancier en PDF en tête de cours ; les quiz de
  préparation avec leurs questions (banque de questions du cours), leurs dates d'ouverture et de fermeture ; chaque
  laboratoire lié en PDF (numéro, session, date de remise) et un devoir « Travail à remettre » avec sa date limite
  (l'heure est lue dans l'encadré, « à 8 h 10 ») ; un devoir pour chaque « À remettre » ; les examens avec la matière
  couverte, aussi dans le calendrier du cours. Organisation au choix : comme le cours de Jo (semaines les plus récentes
  en haut, puis sections Préparations aux cours, Laboratoires, Remises, Examens) ou tout dans les semaines ; chaque
  semaine peut s'ouvrir le lundi. Testé en restaurant le cours 203-SN3-RE A26 dans Moodle 5.1 : 23 sections, 10 quiz
  (questions à choix multiple, calculées, numériques) qui s'affichent et se corrigent, labo, devoirs et événements.
  Whole course as a Moodle backup (.mbz): weekly sections, Échéancier PDF, quizzes with dates, lab PDFs and
  assignments with due dates, exams; restores into Moodle 5.1.
- 40 nouvelles questions (774 au total) : 203-SN1-RE 10, 203-SN2-RE 14, MAN-SEC4 8, MAN-SEC5 8.
  40 new questions.
- **Échéancier** (nouvel écran) : le calendrier de la session (congés, journées qui suivent l'horaire d'un autre
  jour, période des examens finaux), l'horaire de la semaine d'un cours (jours, durée, théorie ou labo, local) et la
  liste des séances dans l'ordre. Chaque séance reçoit sa date ; l'aperçu de l'échéancier se met à jour à chaque
  modification et signale les séances de trop ou les périodes libres. Échéancier en PDF ; une séance d'examen ouvre
  l'écran Générer avec le cours, le numéro et la date. Exemple fourni : 203-SN3-RE, Automne 2026, groupe 2.
  Course schedule (échéancier): semester calendar with holidays and day swaps, weekly schedule, ordered sessions -> dated plan + PDF.
- **Cours complets** (écran Échéancier) : **Dupliquer** un échéancier pour une autre session ou un autre groupe ;
  **Exporter** tout le cours dans un fichier `.cours` (échéancier, calendrier, structures d'examen, questions et
  figures du cours, labos et quiz) et l'**importer** dans l'application de bureau ou web d'un collègue ;
  **Partager** un cours avec tous les utilisateurs ou des collègues choisis (application web), qui le consultent
  dans « Cours partagés avec moi » et le copient dans leur banque pour l'adapter. Une importation n'écrase rien :
  fichiers identiques ignorés, question différente ajoutée sous un autre nom, calendrier différent sous un autre code.
  Whole courses: duplicate, export/import as a .cours file, share with colleagues who copy and adapt them.
- **Quiz** (nouvel écran) et **export Moodle** : des quiz faits de questions de la banque, attachés à une séance de
  l'échéancier (fermeture à 23 h 59 la veille du cours, ouverture le jour du cours précédent). Un clic crée un quiz
  « Préparation au cours de … » pour chaque séance de théorie : la lecture tirée des notions et des questions choisies
  d'après ces notions. Export en XML Moodle (testé sur Moodle 5.1 : les 774 questions de la banque s'importent et se
  corrigent) : questions conceptuelles en choix multiple avec l'explication en rétroaction, questions de développement
  en questions « calculées » dont les valeurs changent d'un étudiant à l'autre, LaTeX rendu par MathJax, figures et
  dessins TikZ inclus dans le fichier. Aperçu du quiz tel que les étudiants le verront, et calendrier .ics de
  l'échéancier (séances, remises, fermeture des quiz).
  Quizzes attached to échéancier sessions, exported as Moodle XML (multichoice + calculated questions, MathJax, figures).
- **Laboratoires** (nouvel écran) : une banque de laboratoires en LaTeX, comme les questions (`labs/<cours>/<nom>.yaml`
  + `.tex`), avec éditeur, aperçu PDF et partage entre collègues (application web). En-tête imprimé : le cours en haut
  à gauche, la session (A26) en haut à droite, « Laboratoire 8 : Transferts de chaleur » centré. Encadré « Travail à
  remettre » en plusieurs variantes par labo (ex. fichier Excel, rapport complet) : chaque échéancier choisit la sienne
  ou écrit un texte propre à la session. Une séance de l'échéancier se lie à un labo de la banque : son numéro, la
  date de remise (par défaut, la période de labo qui suit) et le travail à remettre en découlent et apparaissent dans
  l'échéancier. PDF d'un labo ou ZIP de tous les labos de la session. Exemple fourni : 203-SN3-RE, Laboratoire 8,
  Transferts de chaleur. Format : `docs/lab_format.md`.
  Lab bank: LaTeX labs with a session header and a per-semester « travail à remettre » box, linked from the échéancier.

## [1.0.1] - 2026-11-28

### Ajouté / Added
- Image Docker prête à l'emploi sur ghcr.io (Intel et ARM) : installation et mise à jour avec
  `docker compose pull && docker compose up -d`, sans cloner le projet ni construire l'image.
- Installation en une commande sur macOS et Linux : `curl -fsSL …/install.sh | sh` (aussi pour mettre à jour).
- Figures TikZ dans 33 questions (plans inclinés, poulies, ressorts, pendules, circuits, lentille, miroir,
  fentes de Young…) ; les angles et valeurs affichés suivent les variables de chaque version.
- Figures TikZ dans 76 questions de plus et schémas dans 43 solutions (diagrammes des forces, tracés de rayons,
  couches minces, cône de Mach, modes stationnaires…), tous calculés à partir des variables de chaque version.
- Autant d'examens que nécessaire par cours (plus seulement 1 à 3) et un **examen final** qui pige dans tous les
  thèmes du cours ; chaque examen peut recevoir un titre sur la copie (ex. « Examen de mi-session ») ou être retiré.
  Any number of exams per course, a final exam, custom exam titles. CLI: `examgen generate --exam final`.
- Code du cours imprimé par cours (ex. 203-NYC-05 pour un cours rangé dans le dossier 203-SN3-RE) : il apparaît sur
  l'en-tête et dans le nom des fichiers. Per-course printed course code.

### Corrigé / Fixed
- Application de bureau : l'aperçu PDF d'une question s'affiche maintenant dans la fenêtre sur Linux, Windows et
  macOS (rendu avec pdf.js au lieu du lecteur PDF intégré de la fenêtre, bloqué par la politique de sécurité).
  Desktop app: question PDF previews now show inside the window (pdf.js instead of the webview's PDF plugin).
- Linux (AppImage, .deb) : « Ouvrir dans un onglet », les PDF des examens produits et « Ouvrir le dossier »
  lancent les applications du système sans leur passer les bibliothèques Qt de l'application (plantage de kde-open
  avec « Qt_6.11_PRIVATE_API not found »). / External apps no longer inherit the bundle's Qt libraries.

## [1.0.0] - 2026-11-28

Première version publique / First public release.

### Ajouté / Added
- Génération automatique d'examens à partir d'une banque de questions LaTeX : plusieurs versions avec de nouvelles
  valeurs ou des questions différentes, choix de réponse mélangés, PDF d'examen et de solutionnaire par version.
- Solutions étape par étape calculées avec SymPy, réponses seulement ou solutions rédigées en LaTeX.
- Interface web (React) : Générer, Bibliothèque, Importer avec bouton Tester, Examens produits, Paramètres,
  mode sombre.
- Configuration pour n'importe quel cégep : établissement, logo, professeurs, cours, page couverture, noms des
  fichiers, lettres de session ; un cours peut utiliser la banque d'un autre.
- Banque de départ de 734 questions de physique : 203-SN1-RE, 203-SN2-RE, 203-SN3-RE, MAN-SEC4 et MAN-SEC5.
- Installation en une commande avec `docker compose up -d`.
- Ligne de commande : `examgen generate`, `validate`, `import-folder`, `serve`.
- Page GitHub du projet : bannière, badges, captures d'écran, README bilingue, guide de contribution, code de conduite,
  politique de sécurité, formulaires de tickets et modèle de pull request.
- Intégration continue : tests du moteur avec LaTeX, validation de toute la banque de questions et compilation de
  l'interface sur chaque pull request ; construction et essai de l'image Docker (connexion, export d'un examen,
  téléchargement du ZIP).
- Examens produits : téléchargement en ZIP (tout, examens seulement ou solutionnaires seulement), suppression d'un
  examen, filtre par cours, date de l'examen, professeur et nombre de versions.
- Version mobile et tablette : barre du haut et menu coulissant.
- Structures proposées pour les examens 1 à 3 de 203-SN2-RE, MAN-SEC4 et MAN-SEC5 (4 questions à développement
  et 5 conceptuelles, 100 points, environ 80 minutes de travail sur 2 h). Modifiables dans l'écran Générer.

### Modifié / Changed
- Les PDF s'ouvrent dans le navigateur au lieu d'être téléchargés ; chaque examen est affiché à côté de son
  solutionnaire.
- Aperçu PDF de la bibliothèque dans une fenêtre de l'application (plus de fenêtre bloquée par le navigateur).
- Paramètres : avertissement s'il reste des modifications non enregistrées.
- Le nom du fichier d'une nouvelle question est déduit du titre s'il est laissé vide.
- Nombres affichés à la française (2,7) et confirmations dans l'application plutôt que celles du navigateur.

### Corrigé / Fixed
- Accessibilité : étiquettes reliées aux champs, boutons-icônes nommés, état des interrupteurs annoncé, titre de
  l'onglet selon l'écran.
- Les adresses `/api` inconnues répondent 404 au lieu de renvoyer l'interface.
- Les tests fonctionnent dans un clone neuf, sans préparation.

[Non publié / Unreleased]: https://github.com/JoMeloche/cours_cegep_physique/compare/v3.8.0...HEAD
[3.8.0]: https://github.com/JoMeloche/cours_cegep_physique/compare/v3.7.0...v3.8.0
[3.7.0]: https://github.com/JoMeloche/cours_cegep_physique/compare/v3.6.0...v3.7.0
[3.6.0]: https://github.com/JoMeloche/cours_cegep_physique/compare/v3.5.0...v3.6.0
[3.5.0]: https://github.com/JoMeloche/cours_cegep_physique/compare/v3.4.0...v3.5.0
[3.4.0]: https://github.com/JoMeloche/cours_cegep_physique/compare/v3.3.0...v3.4.0
[3.3.0]: https://github.com/JoMeloche/cours_cegep_physique/compare/v3.2.0...v3.3.0
[3.2.0]: https://github.com/JoMeloche/cours_cegep_physique/compare/v3.1.0...v3.2.0
[3.1.0]: https://github.com/JoMeloche/cours_cegep_physique/compare/v3.0.6...v3.1.0
[3.0.6]: https://github.com/JoMeloche/cours_cegep_physique/compare/v3.0.5...v3.0.6
[3.0.5]: https://github.com/JoMeloche/cours_cegep_physique/compare/v3.0.4...v3.0.5
[3.0.4]: https://github.com/JoMeloche/cours_cegep_physique/compare/v3.0.3...v3.0.4
[3.0.2]: https://github.com/JoMeloche/cours_cegep_physique/compare/v3.0.1...v3.0.2
[3.0.1]: https://github.com/JoMeloche/cours_cegep_physique/compare/v3.0.0...v3.0.1
[3.0.0]: https://github.com/JoMeloche/cours_cegep_physique/compare/v2.1.5...v3.0.0
[2.1.3]: https://github.com/JoMeloche/cours_cegep_physique/compare/v2.1.2...v2.1.3
[2.1.2]: https://github.com/JoMeloche/cours_cegep_physique/compare/v2.1.1...v2.1.2
[2.1.1]: https://github.com/JoMeloche/cours_cegep_physique/compare/v2.1.0...v2.1.1
[2.1.0]: https://github.com/JoMeloche/cours_cegep_physique/compare/v2.0.0...v2.1.0
[2.0.0]: https://github.com/JoMeloche/cours_cegep_physique/compare/v1.0.1...v2.0.0
[1.0.1]: https://github.com/JoMeloche/exam_cegep_physique/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/JoMeloche/exam_cegep_physique/releases/tag/v1.0.0
