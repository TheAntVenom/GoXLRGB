//! Live lighting: colours sent many times a second by another program, drawn over the profile's
//! lighting without changing the profile.
//!
//! Each fader strip has 15 lights. In the 520 byte colour map a fader's block holds its two main
//! colours (4 bytes each), then 15 x RGB from the bottom up. The firmware normally works those 15
//! out itself, but leaves them alone when the fader's display style is 3 or more.

use std::collections::HashMap;
use std::collections::HashSet;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::Duration;

use anyhow::{Context, Result, bail};
use goxlr_ipc::LiveFrame;
use goxlr_types::{Button, EncoderColourTargets, FaderName, SimpleColourTargets};
use goxlr_usb::buttonstate::{ButtonStates, Buttons};
use goxlr_usb::colouring::ColourTargets;
use strum::IntoEnumIterator;
use tokio::time::Instant;

use crate::profile::{standard_to_colour_target, usb_to_standard_button};

pub const PER_LIGHT_STYLE: u8 = 3;
const FADER_LIGHTS: usize = 15;

/// The profile's lighting returns if no frame arrives for this long.
const TIMEOUT: Duration = Duration::from_secs(2);

/// How long frames are refused for after being told the PC is going to sleep. This has to end by
/// itself, as Windows doesn't always say that it woke up (or that it never managed to sleep).
pub const SLEEP_PAUSE: Duration = Duration::from_secs(10);
/// There's nothing to come back for after this one.
pub const SHUTDOWN_PAUSE: Duration = Duration::from_secs(3600);

/// Right after it's connected (when the PC starts, say), a GoXLR can still be busy, and sending it
/// frames then has made it stop answering altogether. So frames wait until it has answered quickly
/// for this long in a row...
pub const SETTLED: Duration = Duration::from_secs(1);
/// ...where a quick answer takes less than this. They usually take a few milliseconds.
pub const QUICK_ANSWER: Duration = Duration::from_millis(100);
/// It's never kept waiting longer than this, in case answers are just slow on some PCs.
pub const LONGEST_WAIT: Duration = Duration::from_secs(20);

type Rgb = [u8; 3];

/// On Linux this opens a page in the browser.
const WINDOW: &str = if cfg!(windows) {
    "GoXLRGB.exe"
} else {
    "goxlrgb-app"
};

/// It's either in our folder or the one above.
fn find_window(our_folder: &Path) -> Option<PathBuf> {
    let folders = our_folder.ancestors().take(2);
    folders.map(|f| f.join(WINDOW)).find(|p| p.is_file())
}

/// Opens the GoXLRGB window. If it's already open, it comes to the front instead.
pub fn open_window() -> Result<()> {
    let exe = std::env::current_exe()?;
    let our_folder = exe.parent().context("The utility has no folder")?;
    let window = find_window(our_folder).context("GoXLRGB wasn't found next to the utility")?;

    let folder = window.parent().unwrap_or(our_folder);
    let mut child = Command::new(&window).current_dir(folder).spawn()?;
    // Linux keeps finished programs around until someone asks how they went.
    std::thread::spawn(move || child.wait());
    Ok(())
}

#[derive(Debug)]
pub struct LiveLighting {
    received: Instant,
    faders: HashMap<FaderName, [Rgb; FADER_LIGHTS]>,
    buttons: HashMap<Button, Rgb>,
    encoders: HashMap<EncoderColourTargets, [Rgb; 3]>,
    simple: HashMap<SimpleColourTargets, Rgb>,
    cover_lit_buttons: bool,
}

impl LiveLighting {
    pub fn parse(frame: &LiveFrame) -> Result<Self> {
        let mut faders = HashMap::new();
        for (fader, colours) in &frame.faders {
            faders.insert(*fader, parse_list(colours).context("Fader colours")?);
        }

        let mut buttons = HashMap::new();
        for (button, colour) in &frame.buttons {
            buttons.insert(*button, parse_rgb(colour)?);
        }

        let mut encoders = HashMap::new();
        for (encoder, colours) in &frame.encoders {
            encoders.insert(*encoder, parse_list(colours).context("Encoder colours")?);
        }

        let mut simple = HashMap::new();
        for (target, colour) in &frame.simple {
            if *target == SimpleColourTargets::Global {
                bail!("Global is not a light");
            }
            simple.insert(*target, parse_rgb(colour)?);
        }

        Ok(Self {
            received: Instant::now(),
            faders,
            buttons,
            encoders,
            simple,
            cover_lit_buttons: frame.cover_lit_buttons,
        })
    }

    pub fn expired(&self) -> bool {
        self.received.elapsed() > TIMEOUT
    }

    pub fn has_fader(&self, fader: FaderName) -> bool {
        self.faders.contains_key(&fader)
    }

    /// Whether both light the same faders and buttons, so only the colours need sending.
    pub fn same_lights(&self, other: &Self) -> bool {
        self.faders.keys().collect::<HashSet<_>>() == other.faders.keys().collect()
            && self.buttons.keys().collect::<HashSet<_>>() == other.buttons.keys().collect()
            && self.cover_lit_buttons == other.cover_lit_buttons
    }

    /// Lit and flashing buttons (muted, effect on..) stay as they are, so they can still be read,
    /// unless the frame asks otherwise.
    fn keeps(&self, state: &ButtonStates) -> bool {
        !self.cover_lit_buttons && matches!(state, ButtonStates::Colour1 | ButtonStates::Flashing)
    }

    /// Makes the buttons we draw on show their colour at full brightness.
    pub fn apply_states(&self, states: &mut [ButtonStates; 24]) {
        for button in Buttons::iter() {
            let state = &mut states[button as usize];
            if self.buttons.contains_key(&usb_to_standard_button(button)) && !self.keeps(state) {
                *state = ButtonStates::Colour2;
            }
        }
    }

    /// `dark` lists faders which should stay off, as their channel is muted.
    pub fn apply_colours(
        &self,
        map: &mut [u8; 520],
        states: &[ButtonStates; 24],
        dark: &[FaderName],
    ) {
        for (fader, lights) in &self.faders {
            if dark.contains(fader) {
                continue;
            }
            let target = match fader {
                FaderName::A => ColourTargets::FadeMeter1,
                FaderName::B => ColourTargets::FadeMeter2,
                FaderName::C => ColourTargets::FadeMeter3,
                FaderName::D => ColourTargets::FadeMeter4,
            };
            let start = target.position(0, true) + 8;
            map[start..start + FADER_LIGHTS * 3].copy_from_slice(lights.as_flattened());
        }

        for button in Buttons::iter() {
            let standard = usb_to_standard_button(button);
            if let Some(colour) = self.buttons.get(&standard)
                && !self.keeps(&states[button as usize])
            {
                let target = standard_to_colour_target(standard);
                for slot in 0..target.get_colour_count() {
                    put(map, target, slot, colour);
                }
            }
        }

        for (encoder, colours) in &self.encoders {
            let target = match encoder {
                EncoderColourTargets::Reverb => ColourTargets::ReverbEncoder,
                EncoderColourTargets::Pitch => ColourTargets::PitchEncoder,
                EncoderColourTargets::Echo => ColourTargets::EchoEncoder,
                EncoderColourTargets::Gender => ColourTargets::GenderEncoder,
            };
            for (slot, colour) in colours.iter().enumerate() {
                put(map, target, slot as u8, colour);
            }
        }

        for (target, colour) in &self.simple {
            let targets: &[ColourTargets] = match target {
                SimpleColourTargets::Global => &[],
                SimpleColourTargets::Accent => {
                    &[ColourTargets::LogoX, ColourTargets::InternalLight]
                }
                SimpleColourTargets::Scribble1 => &[ColourTargets::Scribble1],
                SimpleColourTargets::Scribble2 => &[ColourTargets::Scribble2],
                SimpleColourTargets::Scribble3 => &[ColourTargets::Scribble3],
                SimpleColourTargets::Scribble4 => &[ColourTargets::Scribble4],
            };
            for target in targets {
                put(map, *target, 0, colour);
            }
        }
    }
}

fn put(map: &mut [u8; 520], target: ColourTargets, slot: u8, [r, g, b]: &Rgb) {
    let position = target.position(slot, true);
    map[position..position + 4].copy_from_slice(&[*b, *g, *r, 0xff]);
}

fn parse_rgb(colour: &str) -> Result<Rgb> {
    if colour.len() != 6 || !colour.bytes().all(|b| b.is_ascii_hexdigit()) {
        bail!("Invalid colour {:?}, expected RRGGBB", colour);
    }
    let value = u32::from_str_radix(colour, 16)?;
    Ok([(value >> 16) as u8, (value >> 8) as u8, value as u8])
}

fn parse_list<const N: usize>(colours: &[String]) -> Result<[Rgb; N]> {
    if colours.len() != N {
        bail!("Expected {} colours, got {}", N, colours.len());
    }
    let mut result = [[0; 3]; N];
    for (slot, colour) in result.iter_mut().zip(colours) {
        *slot = parse_rgb(colour)?;
    }
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn frame(json: &str) -> LiveLighting {
        LiveLighting::parse(&serde_json::from_str(json).unwrap()).unwrap()
    }

    fn changed(map: &[u8; 520]) -> Vec<usize> {
        (0..520).filter(|i| map[*i] != 0).collect()
    }

    const IDLE: [ButtonStates; 24] = [ButtonStates::DimmedColour1; 24];

    #[test]
    fn fader_lights_use_the_layout_confirmed_on_the_device() {
        let mut lights = vec!["000000"; 15];
        lights[0] = "010203";
        lights[14] = "0A0B0C";
        let live = frame(&serde_json::json!({"faders": {"B": lights}}).to_string());

        let mut map = [0; 520];
        live.apply_colours(&mut map, &IDLE, &[]);
        let start = 0x50 + 0x38 + 8;
        assert_eq!(map[start..start + 3], [1, 2, 3]);
        assert_eq!(map[start + 42..start + 45], [10, 11, 12]);
        assert_eq!(changed(&map).len(), 6);

        let mut map = [0; 520];
        live.apply_colours(&mut map, &IDLE, &[FaderName::B]);
        assert!(changed(&map).is_empty());
    }

    #[test]
    fn lit_buttons_keep_the_profile_colours() {
        let live = frame(r#"{"buttons": {"Fader1Mute": "112233", "Cough": "112233"}}"#);
        let mut states = IDLE;
        states[Buttons::Fader1Mute as usize] = ButtonStates::Flashing;

        let mut map = [0; 520];
        live.apply_colours(&mut map, &states, &[]);
        let cough = ColourTargets::MicrophoneMute.position(0, true);
        assert_eq!(changed(&map), (cough..cough + 8).collect::<Vec<_>>());
        assert_eq!(map[cough..cough + 4], [0x33, 0x22, 0x11, 0xff]);

        live.apply_states(&mut states);
        assert!(matches!(
            states[Buttons::Fader1Mute as usize],
            ButtonStates::Flashing
        ));
        assert!(matches!(
            states[Buttons::MicrophoneMute as usize],
            ButtonStates::Colour2
        ));
        assert!(matches!(
            states[Buttons::Bleep as usize],
            ButtonStates::DimmedColour1
        ));
    }

    #[test]
    fn every_light_fits_in_the_map() {
        let buttons: HashMap<_, _> = Button::iter().map(|b| (b, "FFFFFF".to_string())).collect();
        let faders: HashMap<_, _> = FaderName::iter()
            .map(|f| (f, vec!["FFFFFF".to_string(); 15]))
            .collect();
        let encoders: HashMap<_, _> = EncoderColourTargets::iter()
            .map(|e| (e, vec!["FFFFFF".to_string(); 3]))
            .collect();
        let simple: HashMap<_, _> = SimpleColourTargets::iter()
            .filter(|s| *s != SimpleColourTargets::Global)
            .map(|s| (s, "FFFFFF".to_string()))
            .collect();
        let live = LiveLighting::parse(&LiveFrame {
            faders,
            buttons,
            encoders,
            simple,
            cover_lit_buttons: true,
        })
        .unwrap();

        let mut map = [0; 520];
        // Covering lit buttons means their state makes no difference.
        live.apply_colours(&mut map, &[ButtonStates::Flashing; 24], &[]);
        let mut states = [ButtonStates::Flashing; 24];
        live.apply_states(&mut states);
        assert!(states.iter().all(|s| matches!(s, ButtonStates::Colour2)));
        // 24 buttons x 2 colours, 4 encoders x 3, accent x 2, 4 scribbles, 4 x 15 fader lights.
        assert_eq!(
            changed(&map).len(),
            (24 * 2 + 4 * 3 + 2 + 4) * 4 + 4 * 15 * 3
        );
    }

    #[test]
    fn bad_frames_are_refused() {
        for json in [
            r#"{"faders": {"A": ["FFFFFF"]}}"#,
            r#"{"buttons": {"Bleep": "FFFFF"}}"#,
            r#"{"buttons": {"Bleep": "+FFFFF"}}"#,
            r#"{"simple": {"Global": "FFFFFF"}}"#,
            r#"{"encoders": {"Echo": ["FFFFFF"]}}"#,
        ] {
            assert!(
                LiveLighting::parse(&serde_json::from_str(json).unwrap()).is_err(),
                "{json}"
            );
        }
        assert!(serde_json::from_str::<LiveFrame>(r#"{"fader": {}}"#).is_err());
    }

    #[test]
    fn window_is_found_beside_or_above() {
        let top = std::env::temp_dir().join(format!("goxlrgb-window-{}", std::process::id()));
        let deep = top.join("a/b");
        std::fs::create_dir_all(&deep).unwrap();
        assert_eq!(find_window(&deep), None);
        std::fs::write(top.join(WINDOW), "").unwrap();
        assert_eq!(find_window(&deep), None); // two folders up is too far
        assert_eq!(find_window(&top.join("a")), Some(top.join(WINDOW)));
        std::fs::write(deep.join(WINDOW), "").unwrap();
        assert_eq!(find_window(&deep), Some(deep.join(WINDOW)));
        std::fs::remove_dir_all(&top).unwrap();
    }

    #[test]
    fn frames_expire() {
        let mut live = frame("{}");
        assert!(!live.expired());
        live.received = Instant::now()
            .checked_sub(TIMEOUT + Duration::from_millis(100))
            .unwrap();
        assert!(live.expired());
    }
}
