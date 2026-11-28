#ifndef CANVAS_RADIO_MUSIC_H
#define CANVAS_RADIO_MUSIC_H

#include <stdint.h>

typedef struct MusicProfile {
    uint8_t tonic;       /* 0-11, starting at C */
    uint8_t mode;        /* Major, minor, Dorian, major pentatonic */
    uint8_t tempo;       /* 55-155 BPM */
    uint8_t groove;      /* Straight, swung, syncopated, spacious */
    uint8_t instrument;  /* Pulse timbre, 0-3 */
    uint8_t texture;     /* Bass and percussion timbre, 0-3 */
    uint8_t density;     /* From one line to a fuller arrangement, 0-3 */
    uint8_t seed;        /* 0-255 */
} MusicProfile;

enum {
    MUSIC_TRACK_GENERATED,
    MUSIC_TRACK_LOFI
};

#define MUSIC_LOFI_BPM 75u
#define MUSIC_LOFI_TONIC 5u

const MusicProfile *music_track_profile(const MusicProfile *profile, uint8_t track);
void music_init(void);
/* Mute the output while the sequencer and playlist clock continue. */
void music_set_enabled(uint8_t enabled);
void music_play(const MusicProfile *profile);
void music_play_track(const MusicProfile *profile, uint8_t track);
/* Change the current sound while leaving any paused playlist queue intact. */
void music_audition_track(const MusicProfile *profile, uint8_t track);
void music_stop(void);

/* Queue a generated profile for the original four-bar interval. */
void music_queue(const MusicProfile *profile);
/* Count unpaused downbeats before switching, or cancel if bars is zero. */
void music_queue_track(const MusicProfile *profile, uint8_t track, uint16_t bars);
void music_queue_pause(uint8_t paused);

/* Cancel a future switch. An already-sounding switch remains reportable. */
void music_queue_cancel(void);
uint8_t music_take_transition(void);

#endif
