# Correction assistée par une IA locale

La correction assistée lit les copies d'examen et les rapports de laboratoire avec un modèle d'IA qui tourne
**sur votre ordinateur** (avec [Ollama](https://ollama.com)). Rien n'est envoyé sur Internet. La fonction est
**désactivée** tant qu'aucune adresse de serveur Ollama n'est entrée dans **Paramètres** : les collègues qui ne
l'utilisent pas ne la voient pas.

## Ce que fait l'IA, et ce qu'elle ne fait pas

| Étape | Qui s'en charge |
|---|---|
| Lire la copie : nom, version, réponse finale de chaque partie (valeur, unité, lettre) | IA de vision (`qwen2.5vl:7b`) pour les numérisations et les photos ; IA texte pour les PDF remplis à l'ordinateur |
| Comparer la réponse à la clé **de la version de l'étudiant** | L'application, par calcul (tolérance de 2 % par défaut). L'IA ne voit jamais les bonnes réponses : elle ne peut pas « être d'accord » avec la clé |
| Signaler ce qui est douteux | L'application : lecture peu certaine, réponse non trouvée, unité différente, facteur 10³ (préfixe oublié), signe |
| Points et commentaires d'un rapport de laboratoire, selon la grille | IA texte (`qwen2.5:14b`), qui propose ; vous décidez |
| Note finale | **Vous** : chaque copie est confirmée à la main |

La démarche d'un problème n'est pas jugée par l'IA : les points d'une partie sont donnés quand la réponse finale est
juste, et vous ajustez les points partiels directement dans le tableau.

## Installation (une fois)

1. Installez Ollama sur l'ordinateur qui a la carte graphique : <https://ollama.com/download>.
2. Téléchargez les deux modèles (environ 6 Go et 9 Go) :

   ```
   ollama pull qwen2.5vl:7b
   ollama pull qwen2.5:14b
   ```

3. Dans **Paramètres → Correction assistée (IA locale)**, entrez `http://localhost:11434`, cliquez **Tester**, puis
   **Enregistrer**. L'entrée **Correction assistée** apparaît dans le menu, sous Évaluations.

**Application web (Docker)** : sur un serveur partagé, l'adresse n'est pas modifiable dans l'application (un enseignant
ne doit pas pouvoir faire appeler n'importe quelle adresse par le serveur). L'administrateur la définit avec une variable
d'environnement, par exemple dans `docker-compose.yml` :

```yaml
    environment:
      EXAMGEN_OLLAMA_URL: http://host.docker.internal:11434
    extra_hosts:
      - "host.docker.internal:host-gateway"
```

**Matériel.** Avec deux RTX 3080 (10 Go chacune), les deux modèles restent chargés en même temps ; comptez de l'ordre
de quelques secondes par page lue et d'une demi-minute par rapport de laboratoire (estimations, selon la longueur). Avec une seule carte de 8 à 12 Go, ça fonctionne
aussi, plus lentement quand les deux modèles alternent. Un portable sans carte graphique est trop lent pour un groupe
entier.

Autres modèles possibles (à changer dans Paramètres) : `gemma3:12b` (vision et texte dans un seul modèle),
`qwen2.5:7b` pour un texte plus rapide, `qwen2.5vl:32b` si vous avez plus de 24 Go de mémoire vidéo.

## Corriger un examen

1. L'examen doit avoir été **produit par l'application** (Générer un examen) : la clé de chaque version vient de la
   fiche `record.json` du dossier de l'examen.
2. Numérisez les copies : **un PDF par étudiant**, 150 à 200 ppp, nommé si possible `nom_prenom.pdf`. Des photos (PNG,
   JPG) fonctionnent aussi.
3. **Correction assistée → Nouvelle correction → Examen**, choisissez l'examen, déposez les fichiers, **Lancer la lecture**.
4. Pour chaque copie : les pages à gauche, ce qui a été lu à droite avec la clé de la version. Les lignes orangées sont à
   vérifier. Corrigez une valeur mal lue (la note se recalcule), changez la version si elle est mal lue, ajustez les
   points partiels, puis **Confirmer et suivante**.
5. **Notes (CSV)** : une ligne par étudiant, une colonne par question, prête pour Excel ou votre logiciel de notes.

Astuce : les réponses **encadrées** sont beaucoup mieux lues. Le pied de page « Version 2 » imprimé par l'application
permet de reconnaître la version sans erreur.

## Corriger des rapports de laboratoire

Le laboratoire doit avoir une **grille d'évaluation** (écran Laboratoires). Déposez les rapports en PDF ou en photos,
et les fichiers Excel (`.xlsx`) ou CSV de données. **Un PDF et un Excel du même nom forment une seule copie**
(`roy_camille.pdf` + `roy_camille.xlsx`). Un rapport numérisé est d'abord transcrit par le modèle de vision, puis le
modèle texte propose des points et un commentaire par critère. Les deux dernières corrections que vous avez confirmées
pour le même laboratoire lui sont données en exemple : ses propositions se rapprochent de votre façon de corriger dès
les premières copies.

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
dans Paramètres. Pour revenir en arrière, remettez `qwen2.5vl:7b`.
