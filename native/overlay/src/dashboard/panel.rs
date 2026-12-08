use serde::Deserialize;

use crate::openvr::RuntimeStopReason;

pub const PANEL_WIDTH: u32 = 1024;
pub const PANEL_HEIGHT: u32 = 800;
pub const CONTROL_IDS: [&str; 4] = ["talk", "translate", "listen", "captions"];
pub const LANGUAGE_SLOT_IDS: [&str; 4] = ["self_source", "self_target", "peer_source", "peer_target"];
pub const LANGUAGE_ROW_CONTROLS: [&str; 2] = ["talk", "listen"];
pub const AUTO_LANGUAGE: &str = "auto";
pub const PICKER_COLUMNS: usize = 6;
pub const PICKER_ROWS: usize = 6;

const MARGIN: f32 = 40.0;
const GAP: f32 = 24.0;
const GRID_TOP: f32 = 132.0;
const GRID_BOTTOM: f32 = 452.0;
const LANGUAGE_TOP: f32 = 476.0;
const LANGUAGE_ROW_HEIGHT: f32 = 96.0;
const LANGUAGE_ROW_GAP: f32 = 16.0;
const LANGUAGE_LABEL_WIDTH: f32 = 176.0;
const LANGUAGE_ARROW_WIDTH: f32 = 56.0;
const PICKER_GAP: f32 = 12.0;
const BACK_WIDTH: f32 = 200.0;
const MAX_TEXT_CHARS: usize = 160;
const MAX_CODE_CHARS: usize = 16;

#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DashboardControl {
    pub id: String,
    pub label: String,
    pub state_label: String,
    pub on: bool,
    pub available: bool,
    #[serde(default)]
    pub pending: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LanguageSlot {
    pub id: String,
    pub title: String,
    pub code: String,
    pub label: String,
    #[serde(default)]
    pub pending: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LanguageOption {
    pub code: String,
    pub label: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DashboardLanguages {
    pub slots: Vec<LanguageSlot>,
    pub options: Vec<LanguageOption>,
    pub auto_label: String,
    pub back_label: String,
}

impl DashboardLanguages {
    pub fn slot(&self, index: usize) -> Option<&LanguageSlot> {
        let id = LANGUAGE_SLOT_IDS.get(index)?;
        self.slots.iter().find(|slot| slot.id == *id)
    }

    pub fn choices(&self, index: usize) -> Vec<(&str, &str)> {
        let mut choices = Vec::new();
        if LANGUAGE_SLOT_IDS.get(index) == Some(&"peer_source") {
            choices.push((AUTO_LANGUAGE, self.auto_label.as_str()));
        }
        choices.extend(
            self.options
                .iter()
                .map(|option| (option.code.as_str(), option.label.as_str())),
        );
        choices.truncate(PICKER_COLUMNS * PICKER_ROWS);
        choices
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DashboardSnapshot {
    pub revision: u64,
    pub title: String,
    pub controls: Vec<DashboardControl>,
    #[serde(default)]
    pub notice: Option<String>,
    #[serde(default)]
    pub languages: Option<DashboardLanguages>,
}

impl DashboardSnapshot {
    pub fn is_valid(&self) -> bool {
        let text_ok = |text: &str| text.chars().count() <= MAX_TEXT_CHARS;
        let code_ok = |code: &str| !code.is_empty() && code.chars().count() <= MAX_CODE_CHARS;
        let mut seen = Vec::new();
        let controls_ok = self.controls.len() <= CONTROL_IDS.len()
            && self.controls.iter().all(|control| {
                let fresh = !seen.contains(&control.id.as_str());
                seen.push(control.id.as_str());
                fresh
                    && CONTROL_IDS.contains(&control.id.as_str())
                    && text_ok(&control.label)
                    && text_ok(&control.state_label)
            });
        let languages_ok = self.languages.as_ref().is_none_or(|languages| {
            let mut slots = Vec::new();
            let mut codes = Vec::new();
            languages.slots.len() <= LANGUAGE_SLOT_IDS.len()
                && languages.options.len() <= PICKER_COLUMNS * PICKER_ROWS
                && text_ok(&languages.auto_label)
                && text_ok(&languages.back_label)
                && languages.slots.iter().all(|slot| {
                    let fresh = !slots.contains(&slot.id.as_str());
                    slots.push(slot.id.as_str());
                    fresh
                        && LANGUAGE_SLOT_IDS.contains(&slot.id.as_str())
                        && code_ok(&slot.code)
                        && text_ok(&slot.title)
                        && text_ok(&slot.label)
                })
                && languages.options.iter().all(|option| {
                    let fresh = !codes.contains(&option.code.as_str());
                    codes.push(option.code.as_str());
                    fresh
                        && option.code != AUTO_LANGUAGE
                        && code_ok(&option.code)
                        && text_ok(&option.label)
                })
        });
        controls_ok
            && languages_ok
            && text_ok(&self.title)
            && self.notice.as_deref().is_none_or(text_ok)
    }

    pub fn control_index(&self, id: &str) -> Option<usize> {
        self.controls.iter().position(|control| control.id == id)
    }
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub enum DashboardInput {
    PointerMove { x: f32, y: f32 },
    PointerDown { x: f32, y: f32 },
    PointerUp { x: f32, y: f32 },
    Shown,
    Hidden,
    Stop(RuntimeStopReason),
    Lost,
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct PanelRect {
    pub left: f32,
    pub top: f32,
    pub right: f32,
    pub bottom: f32,
}

impl PanelRect {
    pub fn contains(&self, x: f32, y: f32) -> bool {
        x >= self.left && x < self.right && y >= self.top && y < self.bottom
    }
}

pub fn control_rect(index: usize) -> PanelRect {
    let width = (PANEL_WIDTH as f32 - MARGIN * 2.0 - GAP) / 2.0;
    let height = (GRID_BOTTOM - GRID_TOP - GAP) / 2.0;
    let column = (index % 2) as f32;
    let row = (index / 2) as f32;
    let left = MARGIN + column * (width + GAP);
    let top = GRID_TOP + row * (height + GAP);
    PanelRect {
        left,
        top,
        right: left + width,
        bottom: top + height,
    }
}

fn language_row_top(row: usize) -> f32 {
    LANGUAGE_TOP + row as f32 * (LANGUAGE_ROW_HEIGHT + LANGUAGE_ROW_GAP)
}

fn language_chip_width() -> f32 {
    (PANEL_WIDTH as f32 - MARGIN * 2.0 - LANGUAGE_LABEL_WIDTH - LANGUAGE_ARROW_WIDTH) / 2.0
}

pub fn language_label_rect(row: usize) -> PanelRect {
    let top = language_row_top(row);
    PanelRect {
        left: MARGIN,
        top,
        right: MARGIN + LANGUAGE_LABEL_WIDTH,
        bottom: top + LANGUAGE_ROW_HEIGHT,
    }
}

pub fn language_arrow_rect(row: usize) -> PanelRect {
    let top = language_row_top(row);
    let left = MARGIN + LANGUAGE_LABEL_WIDTH + language_chip_width();
    PanelRect {
        left,
        top,
        right: left + LANGUAGE_ARROW_WIDTH,
        bottom: top + LANGUAGE_ROW_HEIGHT,
    }
}

pub fn language_slot_rect(slot: usize) -> PanelRect {
    let top = language_row_top(slot / 2);
    let left = MARGIN
        + LANGUAGE_LABEL_WIDTH
        + (slot % 2) as f32 * (language_chip_width() + LANGUAGE_ARROW_WIDTH);
    PanelRect {
        left,
        top,
        right: left + language_chip_width(),
        bottom: top + LANGUAGE_ROW_HEIGHT,
    }
}

pub fn notice_rect() -> PanelRect {
    PanelRect {
        left: MARGIN,
        top: language_row_top(2),
        right: PANEL_WIDTH as f32 - MARGIN,
        bottom: PANEL_HEIGHT as f32 - 16.0,
    }
}

pub fn title_rect() -> PanelRect {
    PanelRect {
        left: MARGIN,
        top: 36.0,
        right: PANEL_WIDTH as f32 - MARGIN,
        bottom: GRID_TOP - 16.0,
    }
}

pub fn picker_title_rect() -> PanelRect {
    PanelRect {
        right: back_rect().left - 16.0,
        ..title_rect()
    }
}

pub fn back_rect() -> PanelRect {
    PanelRect {
        left: PANEL_WIDTH as f32 - MARGIN - BACK_WIDTH,
        top: 32.0,
        right: PANEL_WIDTH as f32 - MARGIN,
        bottom: GRID_TOP - 20.0,
    }
}

pub fn choice_rect(index: usize) -> PanelRect {
    let width = (PANEL_WIDTH as f32 - MARGIN * 2.0 - PICKER_GAP * (PICKER_COLUMNS - 1) as f32)
        / PICKER_COLUMNS as f32;
    let height = (PANEL_HEIGHT as f32 - 32.0 - GRID_TOP - PICKER_GAP * (PICKER_ROWS - 1) as f32)
        / PICKER_ROWS as f32;
    let left = MARGIN + (index % PICKER_COLUMNS) as f32 * (width + PICKER_GAP);
    let top = GRID_TOP + (index / PICKER_COLUMNS) as f32 * (height + PICKER_GAP);
    PanelRect {
        left,
        top,
        right: left + width,
        bottom: top + height,
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Target {
    Control(usize),
    Slot(usize),
    Choice(usize),
    Back,
}

#[derive(Debug, Default, Clone, Copy, PartialEq, Eq)]
pub enum Page {
    #[default]
    Main,
    Picker(usize),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum LocalPending {
    Control { index: usize, on: bool },
    Language { slot: usize, choice: usize },
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum DashboardRequest {
    Control { control: String, enabled: bool },
    Language { slot: String, code: String },
}

#[derive(Debug, Default, Clone, PartialEq, Eq)]
pub struct PointerOutcome {
    pub redraw: bool,
    pub request: Option<DashboardRequest>,
}

#[derive(Debug, Default, Clone, Copy, PartialEq, Eq)]
pub struct PanelPointer {
    pub page: Page,
    pub hover: Option<Target>,
    pub pressed: Option<Target>,
    pub local: Option<LocalPending>,
}

impl PanelPointer {
    pub fn hit_test(&self, snapshot: &DashboardSnapshot, x: f32, y: f32) -> Option<Target> {
        match self.page {
            Page::Main => {
                if let Some(index) =
                    (0..snapshot.controls.len()).find(|index| control_rect(*index).contains(x, y))
                {
                    return Some(Target::Control(index));
                }
                let languages = snapshot.languages.as_ref()?;
                (0..LANGUAGE_SLOT_IDS.len())
                    .find(|slot| {
                        languages.slot(*slot).is_some() && language_slot_rect(*slot).contains(x, y)
                    })
                    .map(Target::Slot)
            }
            Page::Picker(slot) => {
                if back_rect().contains(x, y) {
                    return Some(Target::Back);
                }
                let count = snapshot.languages.as_ref()?.choices(slot).len();
                (0..count)
                    .find(|index| choice_rect(*index).contains(x, y))
                    .map(Target::Choice)
            }
        }
    }

    pub fn control_view(&self, snapshot: &DashboardSnapshot, index: usize) -> (bool, bool) {
        let control = &snapshot.controls[index];
        match self.local {
            Some(LocalPending::Control { index: local, on }) if local == index => (on, true),
            _ => (control.on, control.pending),
        }
    }

    pub fn slot_view<'a>(
        &self,
        languages: &'a DashboardLanguages,
        slot: usize,
    ) -> Option<(&'a str, &'a str, bool)> {
        let current = languages.slot(slot)?;
        if let Some(LocalPending::Language {
            slot: local,
            choice,
        }) = self.local
        {
            if local == slot {
                if let Some(&(code, label)) = languages.choices(slot).get(choice) {
                    return Some((code, label, true));
                }
            }
        }
        Some((current.code.as_str(), current.label.as_str(), current.pending))
    }

    fn enabled(&self, snapshot: &DashboardSnapshot, target: Target) -> bool {
        match target {
            Target::Control(index) => {
                snapshot.controls.get(index).is_some_and(|control| {
                    control.available && !self.control_view(snapshot, index).1
                })
            }
            Target::Slot(slot) => snapshot
                .languages
                .as_ref()
                .and_then(|languages| self.slot_view(languages, slot))
                .is_some_and(|(_, _, pending)| !pending),
            Target::Choice(_) | Target::Back => true,
        }
    }

    fn activate(&mut self, snapshot: &DashboardSnapshot, target: Target) -> Option<DashboardRequest> {
        match target {
            Target::Control(index) => {
                let control = &snapshot.controls[index];
                self.local = Some(LocalPending::Control {
                    index,
                    on: !control.on,
                });
                Some(DashboardRequest::Control {
                    control: control.id.clone(),
                    enabled: !control.on,
                })
            }
            Target::Slot(slot) => {
                self.page = Page::Picker(slot);
                self.hover = None;
                None
            }
            Target::Back => {
                self.page = Page::Main;
                self.hover = None;
                None
            }
            Target::Choice(choice) => {
                let Page::Picker(slot) = self.page else {
                    return None;
                };
                self.page = Page::Main;
                self.hover = None;
                let languages = snapshot.languages.as_ref()?;
                let (code, _) = *languages.choices(slot).get(choice)?;
                let current = languages.slot(slot)?;
                if current.code == code {
                    return None;
                }
                self.local = Some(LocalPending::Language { slot, choice });
                Some(DashboardRequest::Language {
                    slot: LANGUAGE_SLOT_IDS[slot].to_string(),
                    code: code.to_string(),
                })
            }
        }
    }

    pub fn handle(&mut self, snapshot: &DashboardSnapshot, input: DashboardInput) -> PointerOutcome {
        let before = *self;
        let mut request = None;
        match input {
            DashboardInput::PointerMove { x, y } => {
                self.hover = self.hit_test(snapshot, x, y);
            }
            DashboardInput::PointerDown { x, y } => {
                self.hover = self.hit_test(snapshot, x, y);
                self.pressed = self.hover.filter(|target| self.enabled(snapshot, *target));
            }
            DashboardInput::PointerUp { x, y } => {
                self.hover = self.hit_test(snapshot, x, y);
                if let Some(target) = self.pressed.take() {
                    if self.hover == Some(target) && self.enabled(snapshot, target) {
                        request = self.activate(snapshot, target);
                    }
                }
            }
            DashboardInput::Hidden => {
                *self = Self {
                    local: self.local,
                    ..Self::default()
                };
            }
            DashboardInput::Shown | DashboardInput::Stop(_) | DashboardInput::Lost => {}
        }
        PointerOutcome {
            redraw: *self != before,
            request,
        }
    }

    pub fn retain(&mut self, snapshot: &DashboardSnapshot) {
        self.local = None;
        if let Page::Picker(slot) = self.page {
            let open = snapshot
                .languages
                .as_ref()
                .is_some_and(|languages| languages.slot(slot).is_some());
            if !open {
                *self = Self::default();
            }
        }
        let valid = |target: &Target| match *target {
            Target::Control(index) => self.page == Page::Main && index < snapshot.controls.len(),
            Target::Slot(slot) => {
                self.page == Page::Main
                    && snapshot
                        .languages
                        .as_ref()
                        .is_some_and(|languages| languages.slot(slot).is_some())
            }
            Target::Choice(choice) => match self.page {
                Page::Picker(slot) => snapshot
                    .languages
                    .as_ref()
                    .is_some_and(|languages| choice < languages.choices(slot).len()),
                Page::Main => false,
            },
            Target::Back => matches!(self.page, Page::Picker(_)),
        };
        self.hover = self.hover.filter(valid);
        self.pressed = self
            .pressed
            .filter(valid)
            .filter(|target| self.enabled(snapshot, *target));
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn snapshot() -> DashboardSnapshot {
        DashboardSnapshot {
            revision: 1,
            title: "PuriPuly <3".into(),
            controls: CONTROL_IDS
                .iter()
                .enumerate()
                .map(|(index, id)| DashboardControl {
                    id: (*id).into(),
                    label: id.to_uppercase(),
                    state_label: "OFF".into(),
                    on: index == 1,
                    available: index != 2,
                    pending: false,
                })
                .collect(),
            notice: None,
            languages: Some(DashboardLanguages {
                slots: LANGUAGE_SLOT_IDS
                    .iter()
                    .map(|id| LanguageSlot {
                        id: (*id).into(),
                        title: id.to_string(),
                        code: if *id == "peer_source" { "auto" } else { "en" }.into(),
                        label: "English".into(),
                        pending: false,
                    })
                    .collect(),
                options: ["en", "ko", "ja"]
                    .iter()
                    .map(|code| LanguageOption {
                        code: (*code).into(),
                        label: code.to_uppercase(),
                    })
                    .collect(),
                auto_label: "Automatic".into(),
                back_label: "Back".into(),
            }),
        }
    }

    fn center(rect: PanelRect) -> (f32, f32) {
        ((rect.left + rect.right) / 2.0, (rect.top + rect.bottom) / 2.0)
    }

    fn click(pointer: &mut PanelPointer, snapshot: &DashboardSnapshot, rect: PanelRect) -> PointerOutcome {
        let (x, y) = center(rect);
        pointer.handle(snapshot, DashboardInput::PointerDown { x, y });
        pointer.handle(snapshot, DashboardInput::PointerUp { x, y })
    }

    #[test]
    fn main_page_regions_stay_inside_the_panel_without_overlap() {
        let mut rects: Vec<PanelRect> = (0..4).map(control_rect).collect();
        rects.extend((0..4).map(language_slot_rect));
        rects.extend((0..2).map(language_arrow_rect));
        rects.extend((0..2).map(language_label_rect));
        rects.push(notice_rect());
        for (index, rect) in rects.iter().enumerate() {
            assert!(rect.left >= 0.0 && rect.right <= PANEL_WIDTH as f32);
            assert!(rect.top >= title_rect().bottom && rect.bottom <= PANEL_HEIGHT as f32);
            for other in rects.iter().skip(index + 1) {
                let (x, y) = center(*other);
                assert!(!rect.contains(x, y));
            }
        }
    }

    #[test]
    fn picker_grid_fits_every_choice_below_the_back_button() {
        let count = PICKER_COLUMNS * PICKER_ROWS;
        for index in 0..count {
            let rect = choice_rect(index);
            assert!(rect.left >= 0.0 && rect.right <= PANEL_WIDTH as f32 + 0.01);
            assert!(rect.top >= back_rect().bottom && rect.bottom <= PANEL_HEIGHT as f32);
            for other in (index + 1)..count {
                let (x, y) = center(choice_rect(other));
                assert!(!rect.contains(x, y));
            }
        }
        let (x, y) = center(picker_title_rect());
        assert!(!back_rect().contains(x, y));
    }

    #[test]
    fn click_requests_the_opposite_and_shows_it_at_once() {
        let snapshot = snapshot();
        let mut pointer = PanelPointer::default();
        let outcome = click(&mut pointer, &snapshot, control_rect(1));
        assert_eq!(
            outcome.request,
            Some(DashboardRequest::Control {
                control: "translate".into(),
                enabled: false
            })
        );
        assert!(outcome.redraw);
        assert_eq!(pointer.control_view(&snapshot, 1), (false, true));
        let again = click(&mut pointer, &snapshot, control_rect(1));
        assert_eq!(again.request, None);
        pointer.retain(&snapshot);
        assert_eq!(pointer.control_view(&snapshot, 1), (true, false));
    }

    #[test]
    fn pending_control_from_the_app_ignores_clicks() {
        let mut snapshot = snapshot();
        snapshot.controls[0].pending = true;
        let mut pointer = PanelPointer::default();
        assert_eq!(click(&mut pointer, &snapshot, control_rect(0)).request, None);
    }

    #[test]
    fn release_outside_the_pressed_control_cancels() {
        let snapshot = snapshot();
        let mut pointer = PanelPointer::default();
        let (x, y) = center(control_rect(0));
        let (other_x, other_y) = center(control_rect(3));
        pointer.handle(&snapshot, DashboardInput::PointerDown { x, y });
        let outcome = pointer.handle(
            &snapshot,
            DashboardInput::PointerUp {
                x: other_x,
                y: other_y,
            },
        );
        assert_eq!(outcome.request, None);
        assert_eq!(pointer.pressed, None);
    }

    #[test]
    fn unavailable_control_ignores_clicks() {
        let snapshot = snapshot();
        let mut pointer = PanelPointer::default();
        assert_eq!(click(&mut pointer, &snapshot, control_rect(2)).request, None);
    }

    #[test]
    fn language_chip_opens_picker_and_choice_requests_the_language() {
        let snapshot = snapshot();
        let mut pointer = PanelPointer::default();
        assert_eq!(click(&mut pointer, &snapshot, language_slot_rect(2)).request, None);
        assert_eq!(pointer.page, Page::Picker(2));
        let languages = snapshot.languages.as_ref().unwrap();
        assert_eq!(languages.choices(2)[0], ("auto", "Automatic"));
        assert_eq!(languages.choices(3)[0], ("en", "EN"));
        let outcome = click(&mut pointer, &snapshot, choice_rect(3));
        assert_eq!(
            outcome.request,
            Some(DashboardRequest::Language {
                slot: "peer_source".into(),
                code: "ja".into()
            })
        );
        assert_eq!(pointer.page, Page::Main);
        assert_eq!(pointer.slot_view(languages, 2), Some(("ja", "JA", true)));
    }

    #[test]
    fn picking_the_current_language_or_back_sends_nothing() {
        let snapshot = snapshot();
        let mut pointer = PanelPointer::default();
        click(&mut pointer, &snapshot, language_slot_rect(0));
        assert_eq!(click(&mut pointer, &snapshot, choice_rect(0)).request, None);
        assert_eq!(pointer.page, Page::Main);
        click(&mut pointer, &snapshot, language_slot_rect(1));
        assert_eq!(click(&mut pointer, &snapshot, back_rect()).request, None);
        assert_eq!(pointer.page, Page::Main);
        assert_eq!(pointer.local, None);
    }

    #[test]
    fn picker_closes_when_languages_disappear() {
        let mut snapshot = snapshot();
        let mut pointer = PanelPointer::default();
        click(&mut pointer, &snapshot, language_slot_rect(1));
        snapshot.languages = None;
        pointer.retain(&snapshot);
        assert_eq!(pointer, PanelPointer::default());
    }

    #[test]
    fn hover_changes_request_a_redraw_and_hiding_clears_it() {
        let snapshot = snapshot();
        let mut pointer = PanelPointer::default();
        let (x, y) = center(control_rect(0));
        assert!(pointer.handle(&snapshot, DashboardInput::PointerMove { x, y }).redraw);
        assert!(!pointer.handle(&snapshot, DashboardInput::PointerMove { x, y }).redraw);
        assert!(pointer.handle(&snapshot, DashboardInput::Hidden).redraw);
        assert_eq!(pointer, PanelPointer::default());
    }

    #[test]
    fn snapshot_validation_rejects_unknown_or_duplicate_entries() {
        let mut value = snapshot();
        assert!(value.is_valid());
        value.controls[0].id = "chatbox".into();
        assert!(!value.is_valid());
        let mut value = snapshot();
        value.controls[1].id = "talk".into();
        assert!(!value.is_valid());
        let mut value = snapshot();
        value.title = "x".repeat(MAX_TEXT_CHARS + 1);
        assert!(!value.is_valid());
        let mut value = snapshot();
        value.languages.as_mut().unwrap().slots[1].id = "self_source".into();
        assert!(!value.is_valid());
        let mut value = snapshot();
        value.languages.as_mut().unwrap().options[1].code = "auto".into();
        assert!(!value.is_valid());
        let mut value = snapshot();
        value.languages.as_mut().unwrap().slots[0].code = String::new();
        assert!(!value.is_valid());
    }

    #[test]
    fn snapshot_from_python_parses_with_languages() {
        let text = r#"{"revision":3,"title":"PuriPuly <3","controls":[{"id":"talk","label":"TALK","state_label":"ON…","on":true,"available":true,"pending":true}],"notice":null,"languages":{"slots":[{"id":"peer_source","title":"Their language","code":"auto","label":"Automatic detection","pending":false}],"options":[{"code":"ko","label":"Korean"}],"auto_label":"Automatic detection","back_label":"Back"}}"#;
        let value: DashboardSnapshot = serde_json::from_str(text).unwrap();
        assert!(value.is_valid());
        assert!(value.controls[0].pending);
        assert_eq!(value.control_index("talk"), Some(0));
    }
}
