use axum::{
    Json, Router,
    extract::DefaultBodyLimit,
    http::StatusCode,
    response::IntoResponse,
    routing::{get, post},
};
use regex::Regex;
use serde::{Deserialize, Serialize};
use std::{
    collections::HashSet,
    env,
    net::{IpAddr, SocketAddr},
    sync::OnceLock,
};
use tokio::net::TcpListener;

const VERSION: &str = env!("CARGO_PKG_VERSION");
const MAX_TEXT_CHARS: usize = 10_000;
const MAX_DPR_FIELD_CHARS: usize = 4_000;

#[derive(Debug, Deserialize)]
struct AnalyseRequest {
    text: String,
    #[serde(default = "default_workspace")]
    workspace: String,
}
fn default_workspace() -> String { "apu".to_owned() }

#[derive(Debug, Serialize)]
struct TechnicalTerm {
    term: &'static str,
    expansion: &'static str,
    discipline: &'static str,
    status: &'static str,
    note: &'static str,
}

#[derive(Debug, Serialize)]
struct AnalyseResponse {
    workspace: String,
    original: String,
    corrected: String,
    status: &'static str,
    explanations: Vec<String>,
    technical_terms: Vec<TechnicalTerm>,
    engineering_verification: &'static str,
    warning: &'static str,
}

struct GlossaryEntry {
    key: &'static str,
    term: &'static str,
    expansion: &'static str,
    discipline: &'static str,
    note: &'static str,
}
const GLOSSARY: &[GlossaryEntry] = &[
    GlossaryEntry{key:"ahu",term:"AHU",expansion:"Air Handling Unit",discipline:"HVAC",note:"Recognized HVAC term."},
    GlossaryEntry{key:"fcu",term:"FCU",expansion:"Fan Coil Unit",discipline:"HVAC",note:"Recognized HVAC term."},
    GlossaryEntry{key:"vav",term:"VAV",expansion:"Variable Air Volume",discipline:"HVAC",note:"Recognized HVAC term."},
    GlossaryEntry{key:"cav",term:"CAV",expansion:"Constant Air Volume",discipline:"HVAC",note:"Recognized HVAC term."},
    GlossaryEntry{key:"fahu",term:"FAHU",expansion:"Fresh Air Handling Unit",discipline:"HVAC",note:"Confirm project equipment schedule."},
    GlossaryEntry{key:"pahu",term:"PAHU",expansion:"Primary Air Handling Unit",discipline:"HVAC",note:"Confirm project equipment schedule."},
    GlossaryEntry{key:"bms",term:"BMS",expansion:"Building Management System",discipline:"Controls",note:"Recognized MEP term."},
    GlossaryEntry{key:"boq",term:"BOQ",expansion:"Bill of Quantities",discipline:"Project",note:"Recognized project term."},
    GlossaryEntry{key:"dpr",term:"DPR",expansion:"Daily Progress Report",discipline:"Project",note:"Recognized project term."},
    GlossaryEntry{key:"dg",term:"DG",expansion:"Diesel Generator",discipline:"Electrical",note:"Recognized electrical term."},
    GlossaryEntry{key:"ht",term:"HT",expansion:"High Tension",discipline:"Electrical",note:"Confirm voltage class in approved documents."},
    GlossaryEntry{key:"lt",term:"LT",expansion:"Low Tension",discipline:"Electrical",note:"Confirm voltage class in approved documents."},
    GlossaryEntry{key:"css",term:"CSS",expansion:"Centralized Sub Station",discipline:"Electrical",note:"APU abbreviation; verify approved project legend."},
    GlossaryEntry{key:"rmu",term:"RMU",expansion:"Ring Main Unit",discipline:"Electrical",note:"Recognized electrical term."},
    GlossaryEntry{key:"vcb",term:"VCB",expansion:"Vacuum Circuit Breaker",discipline:"Electrical",note:"Recognized electrical term."},
    GlossaryEntry{key:"acb",term:"ACB",expansion:"Air Circuit Breaker",discipline:"Electrical",note:"Recognized electrical term."},
    GlossaryEntry{key:"mccb",term:"MCCB",expansion:"Moulded Case Circuit Breaker",discipline:"Electrical",note:"Recognized electrical term."},
    GlossaryEntry{key:"mcb",term:"MCB",expansion:"Miniature Circuit Breaker",discipline:"Electrical",note:"Recognized electrical term."},
    GlossaryEntry{key:"rccb",term:"RCCB",expansion:"Residual Current Circuit Breaker",discipline:"Electrical",note:"Recognized electrical term."},
    GlossaryEntry{key:"vfd",term:"VFD",expansion:"Variable Frequency Drive",discipline:"Electrical",note:"Recognized electrical term."},
    GlossaryEntry{key:"ups",term:"UPS",expansion:"Uninterruptible Power Supply",discipline:"Electrical",note:"Recognized electrical term."},
    GlossaryEntry{key:"sld",term:"SLD",expansion:"Single Line Diagram",discipline:"Electrical",note:"Recognized drawing term."},
    GlossaryEntry{key:"stp",term:"STP",expansion:"Sewage Treatment Plant",discipline:"PHE",note:"Recognized PHE term."},
    GlossaryEntry{key:"wtp",term:"WTP",expansion:"Water Treatment Plant",discipline:"PHE",note:"Recognized PHE term."},
    GlossaryEntry{key:"ugt",term:"UGT",expansion:"Underground Tank",discipline:"PHE",note:"Confirm approved tank naming."},
    GlossaryEntry{key:"oht",term:"OHT",expansion:"Overhead Tank",discipline:"PHE",note:"Recognized PHE term."},
    GlossaryEntry{key:"phe",term:"PHE",expansion:"Public Health Engineering",discipline:"PHE",note:"Recognized project discipline."},
    GlossaryEntry{key:"hdpe",term:"HDPE",expansion:"High-Density Polyethylene",discipline:"PHE",note:"Recognized pipe material."},
    GlossaryEntry{key:"cpvc",term:"CPVC",expansion:"Chlorinated Polyvinyl Chloride",discipline:"PHE",note:"Recognized pipe material."},
    GlossaryEntry{key:"upvc",term:"uPVC",expansion:"Unplasticized Polyvinyl Chloride",discipline:"PHE",note:"Recognized pipe material."},
    GlossaryEntry{key:"ppr",term:"PPR",expansion:"Polypropylene Random Copolymer",discipline:"PHE",note:"Recognized pipe material."},
    GlossaryEntry{key:"gi",term:"GI",expansion:"Galvanized Iron",discipline:"PHE",note:"Confirm material context."},
    GlossaryEntry{key:"rcc",term:"RCC",expansion:"Reinforced Cement Concrete",discipline:"Civil",note:"Recognized construction term."},
    GlossaryEntry{key:"chws",term:"CHWS",expansion:"Chilled Water Supply",discipline:"HVAC",note:"Confirm pipe-tag convention."},
    GlossaryEntry{key:"chwr",term:"CHWR",expansion:"Chilled Water Return",discipline:"HVAC",note:"Confirm pipe-tag convention."},
    GlossaryEntry{key:"chw",term:"CHW",expansion:"Chilled Water",discipline:"HVAC",note:"Recognized HVAC term."},
    GlossaryEntry{key:"esp",term:"ESP",expansion:"External Static Pressure",discipline:"HVAC",note:"Confirm fan/AHU schedule context."},
    GlossaryEntry{key:"cfm",term:"CFM",expansion:"Cubic Feet per Minute",discipline:"HVAC",note:"Airflow unit."},
    GlossaryEntry{key:"tr",term:"TR",expansion:"Ton of Refrigeration",discipline:"HVAC",note:"Cooling-capacity unit; confirm context."},
    GlossaryEntry{key:"btu",term:"BTU",expansion:"British Thermal Unit",discipline:"HVAC",note:"Thermal unit."},
    GlossaryEntry{key:"fas",term:"FAS",expansion:"Fire Alarm System",discipline:"Fire & Life Safety",note:"Recognized system abbreviation."},
    GlossaryEntry{key:"cctv",term:"CCTV",expansion:"Closed-Circuit Television",discipline:"ELV",note:"Recognized ELV term."},
    GlossaryEntry{key:"elv",term:"ELV",expansion:"Extra Low Voltage",discipline:"ELV",note:"Recognized MEP term."},
    GlossaryEntry{key:"tbt",term:"TBT",expansion:"Tool Box Talk",discipline:"Safety",note:"Recognized site safety term."},
    GlossaryEntry{key:"lpm",term:"LPM",expansion:"Litres per Minute",discipline:"PHE",note:"Flow-rate unit."},
    GlossaryEntry{key:"gpm",term:"GPM",expansion:"Gallons per Minute",discipline:"PHE",note:"Confirm gallon basis."},
    GlossaryEntry{key:"m3/h",term:"m³/h",expansion:"Cubic metres per hour",discipline:"PHE",note:"Flow-rate unit; confirm meter display convention."},
];

fn word_boundary_pattern(term: &str) -> String {
    format!(r"(?i)(^|[^A-Za-z0-9]){}($|[^A-Za-z0-9])", regex::escape(term))
}
// Compile glossary patterns once. This avoids recompilation on every request
// and prevents unbounded memory growth from leaked regex objects.
fn compiled_glossary() -> &'static Vec<(Regex, &'static GlossaryEntry)> {
    static COMPILED: OnceLock<Vec<(Regex, &'static GlossaryEntry)>> = OnceLock::new();
    COMPILED.get_or_init(|| {
        GLOSSARY.iter().map(|entry| {
            let pattern = if entry.key == "m3/h" {
                r"(?i)(^|[^A-Za-z0-9])m\\s*3\\s*/\\s*h($|[^A-Za-z0-9])".to_owned()
            } else {
                word_boundary_pattern(entry.key)
            };
            (Regex::new(&pattern).expect("static glossary regex"), entry)
        }).collect()
    })
}

fn safe_replacements() -> &'static [(Regex, &'static str, &'static str)] {
    static RULES: OnceLock<Vec<(Regex, &'static str, &'static str)>> = OnceLock::new();
    RULES.get_or_init(|| vec![
        (Regex::new(r"(?i)\bair\s*flow\b").unwrap(), "airflow", "In HVAC documentation, “airflow” is normally written as one word."),
        (Regex::new(r"(?i)\bc\s*f\s*m\b").unwrap(), "CFM", "The airflow unit is conventionally written as CFM."),
        (Regex::new(r"(?i)\bkg\s*/\s*cm2\b").unwrap(), "kg/cm²", "Unit typography standardized; verify the specified pressure unit."),
        (Regex::new(r"(?i)\bwork is going on\b").unwrap(), "work is in progress", "“Work is in progress” is more suitable for a formal site update."),
    ])
}

fn analyse(req: AnalyseRequest) -> Result<AnalyseResponse, String> {
    if req.text.trim().is_empty() { return Err("Please enter or transcribe some text.".into()); }
    if req.text.chars().count() > MAX_TEXT_CHARS { return Err(format!("Text is too long (maximum {MAX_TEXT_CHARS} characters).")); }
    let workspace = if req.workspace == "personal" { "personal" } else { "apu" };
    let mut corrected = req.text.trim().to_owned();
    let mut explanations = Vec::new();
    for (pattern, replacement, reason) in safe_replacements() {
        let updated = pattern.replace_all(&corrected, *replacement).into_owned();
        if updated != corrected {
            corrected = updated;
            explanations.push((*reason).to_owned());
        }
    }

    let mut terms = Vec::new();
    let mut seen = HashSet::new();
    if workspace == "apu" {
        for (pattern, entry) in compiled_glossary() {
            if pattern.is_match(&req.text) && seen.insert(entry.term) {
                terms.push(TechnicalTerm {
                    term: entry.term, expansion: entry.expansion, discipline: entry.discipline,
                    status: "recognized_term", note: entry.note,
                });
            }
        }
    }
    if workspace == "personal" {
        explanations.push("Personal workspace selected; APU/MEP terminology hints are disabled.".into());
    } else if terms.is_empty() {
        explanations.push("No glossary match found. Confirm technical terms that may have been misheard.".into());
    }
    if explanations.is_empty() {
        explanations.push("No safe wording change identified. Technical correctness has not been verified.".into());
    }

    let status = if corrected != req.text { "suggested_correction" } else { "no_safe_change" };
    Ok(AnalyseResponse {
        workspace: workspace.to_owned(),
        original: req.text.clone(),
        corrected,
        status,
        explanations,
        technical_terms: terms,
        engineering_verification: "not_performed",
        warning: "Language and glossary checks are not engineering approval. Verify technical decisions against approved drawings, specifications, BOQ, manufacturer data and site conditions.",
    })
}

#[derive(Debug, Deserialize, Default)]
struct DprRequest {
    #[serde(default)] name: String,
    #[serde(default)] date: String,
    #[serde(default)] area: String,
    #[serde(default)] today_work: String,
    #[serde(default)] tomorrow_plan: String,
    #[serde(default)] manpower: String,
    #[serde(default)] materials_received: String,
    #[serde(default)] materials_required: String,
    #[serde(default)] remarks: String,
}
#[derive(Debug, Serialize)]
struct DprResponse {
    draft: String,
    saved: bool,
    submitted: bool,
    warning: &'static str,
}
fn make_dpr_draft(p: DprRequest) -> Result<DprResponse, String> {
    let values = [
        ("NAME", p.name), ("DATE", p.date), ("AREA", p.area),
        ("TODAY'S WORK DONE", p.today_work), ("PLANNING FOR TOMORROW", p.tomorrow_plan),
        ("MANPOWER", p.manpower), ("MATERIAL RECEIVED", p.materials_received),
        ("MATERIAL REQUIRED", p.materials_required), ("ADDITIONAL REMARK / DEPENDENCY", p.remarks),
    ];
    let mut lines = vec![
        "SHAPOORJI PALLONJI & COMPANY LIMITED".to_owned(),
        "DAILY PROGRESS REPORT (MEP) — APU PHASE II".to_owned(),
        String::new(),
    ];
    for (label, value) in values {
        if value.chars().count() > MAX_DPR_FIELD_CHARS {
            return Err(format!("{label} exceeds {MAX_DPR_FIELD_CHARS} characters."));
        }
        lines.push(format!("{label}:"));
        lines.push(if value.trim().is_empty() { "Not provided".to_owned() } else { value.trim().to_owned() });
        lines.push(String::new());
    }
    Ok(DprResponse {
        draft: lines.join("\n").trim().to_owned(),
        saved: false,
        submitted: false,
        warning: "Draft only. Review all entries before copying into the official DPR. Nothing has been saved or submitted.",
    })
}

#[derive(Debug, Deserialize)]
struct WaterFlowRequest {
    previous_m3: f64,
    current_m3: f64,
    duration_minutes: f64,
    #[serde(default)] internal_diameter_mm: Option<f64>,
}
#[derive(Debug, Serialize)]
struct WaterFlowResponse {
    previous_reading_m3: f64,
    current_reading_m3: f64,
    volume_m3: f64,
    volume_litres: f64,
    duration_minutes: f64,
    average_flow_m3_h: f64,
    average_flow_l_min: f64,
    actual_internal_diameter_mm: Option<f64>,
    calculated_velocity_m_s: Option<f64>,
    warning: &'static str,
}
fn calculate_water_flow(p: WaterFlowRequest) -> Result<WaterFlowResponse, String> {
    if !p.previous_m3.is_finite() || !p.current_m3.is_finite() || !p.duration_minutes.is_finite()
        || p.internal_diameter_mm.map(|x| !x.is_finite()).unwrap_or(false) {
        return Err("All numeric values must be finite numbers.".into());
    }
    if p.previous_m3 < 0.0 || p.current_m3 < 0.0 { return Err("Meter readings cannot be negative.".into()); }
    if p.current_m3 < p.previous_m3 { return Err("Current meter reading cannot be less than previous meter reading.".into()); }
    if p.duration_minutes <= 0.0 { return Err("Elapsed time must be greater than zero.".into()); }
    if p.internal_diameter_mm.map(|d| d <= 0.0).unwrap_or(false) {
        return Err("Actual clear internal diameter must be greater than zero.".into());
    }
    let volume = p.current_m3 - p.previous_m3;
    let flow_m3_h = volume * 60.0 / p.duration_minutes;
    let flow_l_min = volume * 1000.0 / p.duration_minutes;
    let velocity = p.internal_diameter_mm.map(|diameter| {
        let area = std::f64::consts::PI * (diameter / 1000.0).powi(2) / 4.0;
        (volume / (p.duration_minutes * 60.0)) / area
    });
    Ok(WaterFlowResponse {
        previous_reading_m3: p.previous_m3,
        current_reading_m3: p.current_m3,
        volume_m3: round(volume, 4),
        volume_litres: round(volume * 1000.0, 2),
        duration_minutes: p.duration_minutes,
        average_flow_m3_h: round(flow_m3_h, 3),
        average_flow_l_min: round(flow_l_min, 2),
        actual_internal_diameter_mm: p.internal_diameter_mm,
        calculated_velocity_m_s: velocity.map(|v| round(v, 3)),
        warning: "Average flow uses totalizer reading difference and elapsed time. Velocity is calculated only when actual clear internal diameter is supplied; nominal DN is not assumed to equal bore. This is not a design or compliance check.",
    })
}
fn round(value: f64, decimals: i32) -> f64 {
    let scale = 10_f64.powi(decimals);
    (value * scale).round() / scale
}

async fn health() -> Json<serde_json::Value> {
    Json(serde_json::json!({"status":"ok","service":"apu-madan-ai-rust","version":VERSION,"runtime":"Rust"}))
}
async fn config() -> Json<serde_json::Value> {
    Json(serde_json::json!({
        "runtime":"Rust",
        "workspaces":["personal","apu"],
        "speech_languages":["hi-IN","en-IN","en-GB"],
        "features":["voice_transcription_client","wording_check","mep_glossary","dpr_draft","water_meter_flow"],
        "persistence":false,
        "production_writes":false
    }))
}
async fn analyse_route(Json(req): Json<AnalyseRequest>) -> Result<Json<AnalyseResponse>, (StatusCode, String)> {
    analyse(req).map(Json).map_err(|e| (StatusCode::BAD_REQUEST, e))
}
async fn dpr_route(Json(req): Json<DprRequest>) -> Result<Json<DprResponse>, (StatusCode, String)> {
    make_dpr_draft(req).map(Json).map_err(|e| (StatusCode::BAD_REQUEST, e))
}
async fn water_flow_route(Json(req): Json<WaterFlowRequest>) -> Result<Json<WaterFlowResponse>, (StatusCode, String)> {
    calculate_water_flow(req).map(Json).map_err(|e| (StatusCode::BAD_REQUEST, e))
}

fn app() -> Router {
    Router::new()
        .route("/health", get(health))
        .route("/api/config", get(config))
        .route("/api/analyse", post(analyse_route))
        .route("/api/dpr-draft", post(dpr_route))
        .route("/api/water-flow", post(water_flow_route))
        .layer(DefaultBodyLimit::max(32 * 1024))
}

#[tokio::main]
async fn main() {
    let bind = env::var("MADAN_AI_BIND").unwrap_or_else(|_| "127.0.0.1:3101".to_owned());
    let address: SocketAddr = bind.parse().expect("MADAN_AI_BIND must be an IP:port address");
    if !address.ip().is_loopback() {
        eprintln!("Refusing to bind Madan AI to a non-loopback address.");
        std::process::exit(2);
    }
    let listener = TcpListener::bind(address).await.expect("failed to bind Rust Madan AI");
    println!("APU Madan AI Rust service listening on http://{address}");
    axum::serve(listener, app())
        .with_graceful_shutdown(async { let _ = tokio::signal::ctrl_c().await; })
        .await.expect("Rust Madan AI server failed");
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn original_is_preserved_and_safe_wording_is_suggested() {
        let result = analyse(AnalyseRequest {
            text: "  AHU air flow is 9000 CFM.  ".into(),
            workspace: "apu".into(),
        }).unwrap();
        assert_eq!(result.original, "  AHU air flow is 9000 CFM.  ");
        assert!(result.corrected.contains("airflow"));
        assert_eq!(result.engineering_verification, "not_performed");
    }

    #[test]
    fn finds_mep_terms_and_personal_mode_disables_glossary() {
        let apu = analyse(AnalyseRequest {
            text: "CSS HT panel and VAV are in progress".into(),
            workspace: "apu".into(),
        }).unwrap();
        assert!(apu.technical_terms.iter().any(|t| t.term == "CSS"));
        assert!(apu.technical_terms.iter().any(|t| t.term == "HT"));
        let personal = analyse(AnalyseRequest {
            text: "AHU and VAV".into(),
            workspace: "personal".into(),
        }).unwrap();
        assert!(personal.technical_terms.is_empty());
    }


    #[test]
    fn recognizes_cubic_metres_per_hour_with_spacing_variants() {
        let result = analyse(AnalyseRequest {
            text: "Water meter flow is 12 m3/h".into(),
            workspace: "apu".into(),
        }).unwrap();
        assert!(result.technical_terms.iter().any(|t| t.term == "m³/h"));
    }

    #[test]
    fn creates_dpr_without_saving_or_submitting() {
        let result = make_dpr_draft(DprRequest {
            area: "CSS Building".into(),
            today_work: "HT panel cable termination".into(),
            ..Default::default()
        }).unwrap();
        assert!(result.draft.contains("CSS Building"));
        assert!(result.draft.contains("Not provided"));
        assert!(!result.saved && !result.submitted);
    }

    #[test]
    fn calculates_water_meter_average_flow_and_velocity() {
        let result = calculate_water_flow(WaterFlowRequest {
            previous_m3: 100.0, current_m3: 101.5,
            duration_minutes: 30.0, internal_diameter_mm: Some(80.0),
        }).unwrap();
        assert_eq!(result.volume_m3, 1.5);
        assert_eq!(result.average_flow_m3_h, 3.0);
        assert!(result.calculated_velocity_m_s.unwrap() > 0.0);
    }

    #[test]
    fn rejects_invalid_flow_inputs() {
        assert!(calculate_water_flow(WaterFlowRequest {
            previous_m3: 5.0, current_m3: 4.0, duration_minutes: 10.0,
            internal_diameter_mm: None,
        }).is_err());
        assert!(calculate_water_flow(WaterFlowRequest {
            previous_m3: 5.0, current_m3: 6.0, duration_minutes: 0.0,
            internal_diameter_mm: None,
        }).is_err());
    }
}
