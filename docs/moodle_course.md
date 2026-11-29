# Cours Moodle (.mbz)

Le bouton **Moodle** de l'écran Échéancier crée une sauvegarde Moodle de tout le cours. Dans Moodle :
*Administration du cours › Restauration* (ou *Restaurer un cours* dans une catégorie), puis déposer le fichier `.mbz`.
Restaurer dans un cours existant en choisissant « Fusionner » ajoute les sections et activités sans rien effacer.

## Ce que contient la sauvegarde

| Dans Moodle | Vient de |
|---|---|
| Section générale : titre du cours, groupe, enseignant, **Échéancier** (PDF) | l'échéancier et la configuration du cours |
| Une section par semaine, « Semaine 3 (31 août – 4 septembre) » | le calendrier de la session |
| Résumé de la semaine : chaque séance (date, Théo/Labo, durée, local, notions, activité), congés | les séances datées |
| Étiquette « À faire » de la semaine | quiz à faire, travaux à remettre (date et heure limites), examens |
| **Préparations aux cours** : un test (quiz) par quiz de l'échéancier | quiz liés aux séances (écran Quiz) |
| **Laboratoires** : le PDF de chaque labo et un devoir « Travail à remettre » | labos de la banque liés aux séances |
| **Remises** : un devoir par « À remettre » d'une séance (option) | champ « À remettre » des séances |
| **Examens** : date et matière couverte ; événement dans le calendrier du cours | séances d'examen |

- Les questions des quiz vont dans la banque de questions du cours, une catégorie par quiz. Questions conceptuelles en
  choix multiple, questions de développement en questions calculées (valeurs différentes d'un étudiant à l'autre),
  sinon numériques. Ouverture et fermeture : celles du quiz, sinon celles de l'échéancier (fermeture 23 h 59 la veille
  du cours).
- Un devoir de labo s'ouvre le jour du labo et se ferme à la date de remise de l'échéancier, à l'heure écrite dans
  l'encadré « Travail à remettre » (« à 8 h 10 »), sinon à l'heure limite choisie dans la fenêtre d'export (23 h 59).
- Les heures sont celles du Québec (America/Toronto).
- Rien des étudiants : ni inscriptions, ni notes, ni groupes. Le cours restauré est caché aux étudiants : rendez-le
  visible dans ses paramètres quand il est prêt.

## Options

- **Organisation** : « Semaines + sections Quiz, Labos, Examens » (comme le cours de Jo) ou « Tout dans les semaines »
  (le quiz, le labo et ses devoirs dans la semaine où ils ont lieu).
- **Semaine en cours en haut** : la semaine 18 en haut, la semaine 1 en bas.
- **Ouvrir chaque semaine le lundi** : une restriction par date sur chaque section de semaine.
- **Devoir pour chaque « À remettre »** et **heure limite des remises**.

## Compatibilité

La sauvegarde suit le format de Moodle 5.1 (banque de questions du cours en activité « qbank »). Elle a été restaurée
dans Moodle 5.1 ; une version plus ancienne de Moodle refuse les sauvegardes faites par une version plus récente.
