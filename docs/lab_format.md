# Format des laboratoires

Chaque laboratoire de la banque tient dans deux fichiers, à côté des questions :

```
labs/<cours>/<nom>.yaml   titre, numéro par défaut, figures, variantes du travail à remettre
labs/<cours>/<nom>.tex    le texte du laboratoire, en LaTeX, sans préambule
```

L'écran **Laboratoires** de l'application lit et écrit ces fichiers.

## Le fichier .yaml

```yaml
title: Transferts de chaleur
number: 8            # numéro par défaut ; l'échéancier le remplace
duration_h: 3        # facultatif
figures: []          # images de figures/, insérées avec \includegraphics{Figures/nom.png}
tags: [chaleur]
remettre:
  title: Rapport à remettre          # titre de l'encadré (défaut : Travail à remettre)
  default: Fichier Excel             # variante par défaut ; « aucun » = pas d'encadré ; absent = la première
  variants:
  - name: Fichier Excel
    text: |-
      Remettez votre fichier \textit{Excel} sur \textit{Moodle} avant le <<date_remise>> à 8\,h\,10.
  - name: Rapport complet
    text: |-
      Remettez un rapport complet avant le <<date_remise>>.
```

Dans le texte d'une variante, l'échéancier remplace :

| Champ | Exemple |
|---|---|
| `<<date_remise>>` | jeudi 8 mai (la période de labo qui suit le labo, ou la date choisie) |
| `<<date_labo>>` | lundi 28 avril |
| `<<numero>>` | 8 |
| `<<titre>>`, `<<session>>`, `<<cours>>` | Transferts de chaleur, A26, Ondes et physique moderne (203-SN3-RE) |

Sans échéancier (aperçu dans l'écran Laboratoires), une date inconnue s'imprime comme une ligne à remplir.

## Le fichier .tex

Le texte seulement : le gabarit ajoute le préambule, l'en-tête (cours à gauche, session à droite) et le titre centré
« Laboratoire 8 : Transferts de chaleur ». Commandes offertes :

- `\labsection{Buts}` : un titre de section dans le style des laboratoires ;
- `\TravailARemettre` : place l'encadré ici plutôt qu'à la fin.

Paquets disponibles : amsmath, amssymb, siunitx, enumitem, graphicx, xcolor, tikz. Le gabarit se remplace par
cours ou pour toute la banque en déposant un `lab.tex` dans `templates/<cours>/` ou `templates/`.

## Dans l'échéancier

Une séance de labo se lie à un laboratoire (`lab: 203-SN3-RE/transferts_chaleur`). Le numéro vient du texte
« Laboratoire 8 : … » de la séance, sinon de l'ordre des labos, sinon de `lab_number`. Un labo donné en deux
séances (partie 1, partie 2) se remet à la période de labo qui suit la deuxième. La séance peut préciser
`remettre` (nom d'une variante ou `aucun`), `remettre_text` (un texte propre à cette session) et `remettre_date`.
