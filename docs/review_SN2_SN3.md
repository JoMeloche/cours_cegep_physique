# Revue des questions 203-SN2-RE, 203-SN3-RE et des ajouts de la 2.1.2 (641 questions)

Portée : 203-SN2-RE (179), 203-SN3-RE (366) et les questions ajoutées en 2.1.2 hors SN2/SN3 :
203-SN1-RE Gravitation, Mouvement_relatif, Centre_masse et Moment_cinetique (48), MAN-SEC4 Ingenierie_mecanique et
Terre_espace (24), MAN-SEC5 Loi_Hooke et Plan_incline (24).

Vérifications faites : validateur de l'app (5 tirages, compilation) ; 150 tirages par question (contraintes,
valeurs non finies, taux d'acceptation) ; comparaison automatique, sur 40 tirages, entre le corrigé (`parts`) et
chaque valeur calculée du `.sol.tex` ; recherche des longs nombres SI affichés bruts ; relecture de la physique,
des plages de valeurs, du français, des unités et des QCM (dont `pin_last` pour « Aucune de ces réponses »).

Résultat : 641/641 valides après corrections. 25 questions corrigées : 3 erreurs de physique ou de corrigé,
1 doublon, 1 formulation, 20 plages de valeurs irréalistes. Aucun long nombre SI affiché brut, et la seule
réponse « Aucune de ces réponses » (c_cond_serie_grandeur_commune) est déjà épinglée en dernier.

## Erreurs de physique ou de corrigé

| Question | Problème | Correction |
|---|---|---|
| SN2 Particules_champ_electrique/pce_electron_entre_plaques | Corrigé d) : ΔV = 2·E·d (le double de la bonne valeur ; le `.sol.tex` était juste) | ΔV = E·d |
| SN3 Reflexion_refraction/rr_miroirs_angle | b) donnait β₂ = α − β₁ (triangle mal posé) ; c) affirmait que chaque réflexion dévie de 180° − 2β | β₂ = 180° − α − β₁ ; déviation 2β₁ + 2β₂ = 360° − 2α (réponse c inchangée) ; contrainte 90 ≤ α + β₁ ≤ 170 pour que β₂ reste entre 10° et 90° |
| SN1 Moment_cinetique/mc_satellite_ellipse | rp, ra et vp tirés indépendamment : orbite impossible (l'énergie n'était pas conservée, ex. rp = 6700 km, vp = 8 km/s donne ra ≈ 7800 km et non 10 000 à 40 000 km) | contrainte : vp égal (à 0.05 km/s près) à la vitesse au périgée de l'ellipse (rp, ra) ; plage de vp 7.0 à 10.5 km/s |

## Doublon et formulation

| Question | Problème | Correction |
|---|---|---|
| SN2 Particules_champ_electrique/c_pce_energie_gagnee | Doublon de Potentiel_electrique/c_pot_proton_alpha (énergie du proton et de l'alpha) | réécrite : lequel va le plus vite ? (le proton, √2 ≈ 1.41 fois plus vite) |
| SN3 MHS/mass-ressort_lune | « en apesanteur apparente » sur la Lune | « dans la faible gravité lunaire » |

## Plages de valeurs irréalistes

| Question | Problème | Correction |
|---|---|---|
| SN2 Courant_resistance/cr_rallonge_cuivre | 15 A dans un fil de 0.8 mm : chute de 33 V, 466 W perdus | D : 1.0 à 2.1 mm ; contrainte chute de tension < 6 V |
| SN2 Courant_alternatif/ca_pertes_ligne | Pertes jusqu'à 6.2 GW, plus que la puissance transportée | contrainte pertes < 15 % de P à la tension basse |
| SN2 Force_magnetique/fm_cyclotron | Protons à 0.48c (108 MeV) avec des formules classiques | contrainte v < 6×10⁷ m/s (≤ 17 MeV) |
| SN2 Particules_champ_electrique/pce_proton_oblique | Proton qui monte jusqu'à 1.75 m entre les plaques d'un condensateur | E : 1000 à 20 000 N/C ; contrainte hauteur max < 5 cm |
| SN2 Potentiel_electrique/pot_proton_noyau | Distance minimale plus petite que le noyau (ex. Cu à 8 MeV) | contrainte distance minimale > 8 fm |
| SN3 Corps_gris/cg_radiateur | Radiateur à eau chaude à 189 °C | contrainte température requise < 90 °C |
| SN3 Intensite/int_plusieurs_sources | Un étudiant à 85 dB, tolérance jusqu'à 100 dB | b1 : 55 à 70 dB ; bmax : 70 à 85 dB |
| SN3 Miroirs_lentilles/ml_appareil_photo | Image de 200 mm sur un capteur 24×36 mm | d1 : 2 à 10 m ; contrainte image < 34 mm |
| SN3 Resolution/rsl_laser_lune | Taux d'acceptation 1.8 % (X jusqu'à 5 km, presque toujours rejeté) | X : 0.2 à 1.0 km (acceptation 18 %) |
| SN1 Gravitation/grav_masse_planete_lune | Planète jusqu'à 3×10²⁹ kg (0.16 masse solaire), lune à 116 km/s | contrainte 3×10²³ < M < 4×10²⁷ kg (≈ 2 Jupiter) |
| SN1 Gravitation/grav_vitesse_liberation | g jusqu'à 1080 m/s² (10 masses terrestres dans 0.3 rayon terrestre) | contrainte masse volumique entre 0.3 et 1.6 fois celle de la Terre (g ≤ 28 m/s²) |
| SN1 Moment_cinetique/mc_rondelle_trou | Tension jusqu'à 1800 N, rondelle à 20 m/s | contrainte tension finale < 100 N |
| SN1 Moment_cinetique/mc_etoile_effondrement | Étoile à neutrons de période 0.27 ms (plus vite que la limite de rupture) | contrainte période finale > 1 ms |
| SN1 Mouvement_relatif/mr_pluie_vitre | Pluie qui tombe à 65 m/s | angle : 30 à 80° ; contrainte vitesse de la pluie entre 3 et 10 m/s |
| SN1 Mouvement_relatif/mr_trottoir_roulant | 17 min pour 100 m à contresens (vm − vt = 0.1 m/s) | contrainte vm − vt ≥ 0.4 m/s |
| MAN-SEC4 Terre_espace/te_seisme_distance | Rapport vP/vS entre 1.3 et 2.5 | contrainte 1.6 < vP/vS < 1.85 |
| MAN-SEC5 Loi_Hooke/hk_fleche_arc | Arc de 440 N (100 lb), flèche à 102 m/s | contraintes force ≤ 300 N, vitesse < 80 m/s |
| MAN-SEC5 Loi_Hooke/hk_ressort_vertical_energie | Balle de jouet lancée à 19 m | contrainte hauteur < 5 m |
| MAN-SEC5 Plan_incline/pi_caisse_rampe | Rampe de déménagement à 49° | contrainte h < 0.5·L (≤ 30°) |
| MAN-SEC5 Plan_incline/pi_skieur_frottement | Skieur à 150 km/h | contrainte vitesse finale < 25 m/s |

## Vérifié et laissé tel quel

- Les écarts de `si` signalés à l'affichage (1.66e-27, 1.5e11, 1.6e-16, 0.0175, 0.105, etc.) étaient des arrondis
  de mon outil : les fichiers contiennent bien 1.661e-27, 1.496e11, 1.602e-16, π/180, π/30, etc.
- cond_double_vitrage et cond_fenetre utilisent des températures de surface idéalisées : montage classique,
  et cond_fenetre l'explique déjà en c).
- Les mises en situation humoristiques (village vacances lunaire, etc.) sont conservées.
- Les autres écarts de la comparaison automatique sont des faux positifs (angles affichés sans `\fpeval`,
  conventions de signe, réponses en km au lieu de m).
