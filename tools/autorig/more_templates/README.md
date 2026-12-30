# templates_lgpl/: Pinocchio skeletons (LGPL-2.1)

This directory contains template skeletons derived from Pinocchio (Ilya
Baran and Jovan Popović, 2007), distributed under the **GNU Lesser General
Public License version 2.1**. That is why they are kept apart from the rest of
the package and are distributed **under the LGPL-2.1** (full text:
`LICENSE-LGPL-2.1.txt`), whatever licence the team chooses for autorig's
code. Each file's header states its origin and the dated list of changes
(section 2b of the licence).

| File | Content | Own changes |
|---|---|---|
| human, kinect, quad, quad_tail, horse, reptile, centaur | skeletons provided by the team (Annex B), converted to YAML | — |
| human_neck, kinect_neck | derived from human / kinect | new neck, `snap` |
| horse_fetlock | derived from horse | fetlocks; proportions from _canyon's rig (CC-BY 3.0: credit _canyon) |

Pending for the team: confirm, for each base file, which version of
Pinocchio's code (or a derivative) it comes from and its exact copyright
notice.

autorig does not depend on these files to work: the own templates
(`templates/`: humanoid, humanoid_t, dog, dog_tailup, dog_paws, dog_paws_tailup, horse_alex, horse_alex_tail, horse_alex_neck, theropod)
contain no Pinocchio data. `autorig.skeleton.find_template(name)` searches
both directories.
