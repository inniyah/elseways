# Walking, jogging and running from real motion capture (CMU)

| Clip | Capture | Speed (for 1.8 m) | Cadence | In place of Quaternius's |
|---|---|---|---|---|
| `Walk_Loop` | CMU 35_06 | 1.2 m/s | 108 steps a minute | Walk_Loop |
| `Walk_Brisk_Loop` | CMU 08_01 | 1.6 m/s | 119 steps a minute | (new: a brisk walk) |
| `Jog_Light_Loop` | CMU 16_36 | 2.8 m/s | 153 steps a minute | (new: a jog) |
| `Jog_Steady_Loop` | CMU 35_18 | 3.2 m/s | 155 steps a minute | (new: a jog) |
| `Run_Loop` | CMU 16_46 | 4.3 m/s | 178 steps a minute | Jog_Fwd_Loop |

Quaternius's walk and jog look stiff and overdone. Each of these is in place
and with root motion (`_root_motion`), clips of the `humanoid` template
(`skeleton: humanoid`), as those of `../quaternius/clips_humanoid/`, and fit
any human rig; they need autorig's mended retargeting (v41.12). Some names are
Quaternius's too: a character's manifest takes them with a prefix
(`prefix: CMU_`, as male's and mannequin's), and tools/make_character.py
prefers them to Quaternius's. There is no sprint (CMU has none in a straight
line): Quaternius's Sprint_Loop.

The root motion's speed is measured on the template, by the foot on the
ground, not taken from the capture (whose subject has other proportions).

Made again, or others from captures (`captures/`, BVH; walking `--cycle 0.8 1.6`,
running the default):

    python3 clip_from_capture.py captures/35_06.bvh clips_humanoid/Walk_Loop --cycle 0.8 1.6

which drops the first frame's T pose, makes the root (absolute in these
conversions) relative, turns it to go towards +z, finds the cycle that closes
best and shares out what is left so that the loop doesn't jump, and writes it
in place and with root motion.

## License

Data from the CMU Graphics Lab Motion Capture Database (mocap.cs.cmu.edu), as
BVH by Bruce Hahne (github.com/meshula/cmu-mocap). By CMU, free to use in
research and commercial projects. They ask, of what is published, for this
acknowledgement: "The data used in this project was obtained from
mocap.cs.cmu.edu. The database was created with funding from NSF EIA-0196217."
