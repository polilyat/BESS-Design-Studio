#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use serde_json::{json, Value};
use std::io::{BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};
use std::sync::{Arc, Mutex};
use tauri::{Manager, State};
use tauri_plugin_dialog::DialogExt;

struct Settings {
    executable: PathBuf,
    database: PathBuf,
    fixtures: PathBuf,
}

struct Core {
    settings: Settings,
    process: Mutex<Option<Process>>,
}

struct Process {
    child: Child,
    input: ChildStdin,
    output: BufReader<ChildStdout>,
    next_id: u64,
}

fn error(code: &str, message: impl ToString) -> Value {
    json!({ "code": code, "message": message.to_string() })
}

impl Process {
    fn launch(settings: &Settings) -> std::io::Result<Self> {
        let mut command = Command::new(&settings.executable);
        command
            .arg("--db")
            .arg(&settings.database)
            .arg("--fixtures")
            .arg(&settings.fixtures)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::inherit());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x08000000); // CREATE_NO_WINDOW keeps the console sidecar hidden.
        }
        let mut child = command.spawn()?;
        let input = child.stdin.take().expect("piped sidecar stdin");
        let output = BufReader::new(child.stdout.take().expect("piped sidecar stdout"));
        Ok(Self {
            child,
            input,
            output,
            next_id: 0,
        })
    }

    fn request(&mut self, method: &str, params: Value) -> Result<Result<Value, Value>, String> {
        self.next_id += 1;
        let id = self.next_id;
        let message = json!({ "id": id, "method": method, "params": params });
        writeln!(self.input, "{message}")
            .and_then(|_| self.input.flush())
            .map_err(|err| err.to_string())?;
        let mut line = String::new();
        let size = self.output.read_line(&mut line).map_err(|err| err.to_string())?;
        if size == 0 {
            return Err("Tiến trình Python đã đóng kết nối.".into());
        }
        let mut reply: Value = serde_json::from_str(&line).map_err(|err| err.to_string())?;
        if reply["id"].as_u64() != Some(id) {
            return Err("Phản hồi Python có ID không khớp.".into());
        }
        if let Some(result) = reply.as_object_mut().and_then(|body| body.remove("result")) {
            return Ok(Ok(result));
        }
        if let Some(failure) = reply.as_object_mut().and_then(|body| body.remove("error")) {
            return Ok(Err(failure));
        }
        Err("Phản hồi Python thiếu kết quả.".into())
    }
}

impl Drop for Process {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

impl Core {
    fn request(&self, method: &str, params: Value) -> Result<Value, Value> {
        let mut slot = self
            .process
            .lock()
            .map_err(|_| error("sidecar_unavailable", "Kết nối với Python đã bị gián đoạn."))?;
        if slot.is_none() {
            *slot = Some(Process::launch(&self.settings).map_err(|err| error("sidecar_unavailable", err))?);
        }
        let result = slot.as_mut().expect("started sidecar").request(method, params);
        match result {
            Ok(response) => response,
            Err(message) => {
                *slot = None;
                Err(error("sidecar_unavailable", message))
            }
        }
    }
}

#[tauri::command]
async fn bess_request(
    method: String,
    params: Value,
    core: State<'_, Arc<Core>>,
) -> Result<Value, Value> {
    if !matches!(
        method.as_str(),
        "get_study" | "get_revision" | "get_engineering" | "preview_route" | "apply_design_change" | "get_standards"
            | "get_cad" | "load_step_fixture" | "remove_step"
            | "get_c1_review" | "preview_c1_review" | "save_c1_review" | "check_c1_review" | "decide_c1_review" | "export_c1_review"
            | "get_design_workspace" | "preview_design_workspace" | "save_design_workspace" | "import_design_fixture"
            | "preview_design_survey" | "commit_design_survey"
            | "get_design_survey_draft" | "save_design_survey_draft" | "discard_design_survey_draft"
            | "measure_design_cad_clearance"
            | "calculate_design_protection" | "save_design_protection" | "list_design_protection" | "get_design_protection"
            | "check_design_workspace" | "decide_design_workspace" | "export_design_workspace"
            | "preview_design_assistant_waypoint" | "confirm_design_assistant_waypoint" | "record_design_assistant_waypoint_input"
            | "studio_local_workspaces" | "studio_local_create_workspace" | "studio_local_workspace_rpc" | "studio_local_notes"
            | "get_design_twin" | "export_design_twin_sample" | "import_design_twin" | "find_design_sources" | "open_design_source" | "save_design_source"
            | "get_knowledge" | "get_knowledge_document" | "open_knowledge_source"
            | "list_solver_jobs" | "get_solver_job" | "start_solver_job" | "cancel_solver_job" | "retry_solver_job" | "export_solver_job"
            | "get_simulations" | "get_simulation_result" | "start_simulation"
            | "get_research" | "start_research" | "review_research" | "apply_research"
            | "get_research_activity" | "send_research_message"
            | "open_research_source"
            | "get_site_rule_context" | "set_site_rule_dossier" | "set_site_rule_enabled" | "record_site_rule_packet"
            | "get_chatgpt" | "start_chatgpt" | "sign_out_chatgpt"
            | "select_chatgpt_account" | "list_chatgpt_models"
            | "studio_connection" | "studio_host_runtime" | "studio_connect" | "studio_sign_out" | "studio_activate"
            | "studio_reset_password" | "studio_change_password" | "studio_projects" | "studio_select_project"
            | "studio_create_project" | "studio_get_module" | "studio_change_module"
            | "studio_create_electrical_sample" | "studio_preview_sample_endpoint" | "studio_apply_sample_endpoint"
            | "studio_rename_project" | "studio_get_module_controls" | "studio_get_module_heat" | "studio_get_cooling"
            | "studio_export_module_step" | "studio_render_powerstack" | "studio_render_status"
            | "studio_export_concept" | "studio_concept_catalog" | "studio_concept_knowledge" | "studio_publish_component"
            | "studio_component_geometry"
            | "studio_chat" | "studio_send" | "studio_events" | "studio_stop" | "studio_retry" | "studio_answer_clarification"
            | "studio_project_version" | "studio_admin_users" | "studio_admin_project_members" | "studio_admin_remove_project_member"
            | "studio_admin_invite" | "studio_admin_reset"
    ) {
        return Err(error("unknown_method", "Lệnh Studio không được hỗ trợ."));
    }
    let core = Arc::clone(core.inner());
    tauri::async_runtime::spawn_blocking(move || core.request(&method, params))
        .await
        .map_err(|err| error("sidecar_unavailable", err))?
}

#[tauri::command]
async fn import_step_file(
    app: tauri::AppHandle,
    core: State<'_, Arc<Core>>,
    expected_revision_id: String,
    expected_cad_version: u64,
    part_id: String,
    rotation_deg: f64,
) -> Result<Option<Value>, Value> {
    let core = Arc::clone(core.inner());
    tauri::async_runtime::spawn_blocking(move || {
        let Some(selection) = app
            .dialog()
            .file()
            .set_title("Chọn mô hình STEP")
            .add_filter("STEP", &["step", "stp"])
            .blocking_pick_file()
        else {
            return Ok(None);
        };
        let path = selection.into_path().map_err(|err| error("invalid_step_path", err))?;
        core.request("import_step", json!({
            "expectedRevisionId": expected_revision_id,
            "expectedCadVersion": expected_cad_version,
            "partId": part_id,
            "rotationDeg": rotation_deg,
            "path": path
        })).map(Some)
    })
    .await
    .map_err(|err| error("sidecar_unavailable", err))?
}

#[tauri::command]
async fn save_cad_report(
    app: tauri::AppHandle,
    core: State<'_, Arc<Core>>,
    expected_revision_id: String,
    expected_cad_version: u64,
    format: String,
) -> Result<Option<Value>, Value> {
    let label = match format.as_str() {
        "pdf" => "Bản vẽ PDF",
        "dxf" => "Bản vẽ DXF",
        "csv" => "BOM CSV",
        _ => return Err(error("invalid_report_format", "Chọn PDF, DXF hoặc CSV.")),
    };
    let core = Arc::clone(core.inner());
    tauri::async_runtime::spawn_blocking(move || {
        let Some(selection) = app
            .dialog()
            .file()
            .set_title("Xuất hồ sơ kỹ thuật")
            .set_file_name(format!("40HC-CAD-{expected_cad_version}.{format}"))
            .add_filter(label, &[format.as_str()])
            .blocking_save_file()
        else {
            return Ok(None);
        };
        let path = selection.into_path().map_err(|err| error("invalid_report_path", err))?;
        core.request("export_cad_report", json!({
            "expectedRevisionId": expected_revision_id,
            "expectedCadVersion": expected_cad_version,
            "format": format,
            "path": path
        })).map(Some)
    })
    .await
    .map_err(|err| error("sidecar_unavailable", err))?
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .setup(|app| {
            let argv = std::env::current_exe()?;
            let executable = argv.with_file_name(if cfg!(windows) {
                "bess-core.exe"
            } else {
                "bess-core"
            });
            let data_dir = std::env::var_os("BESS_STUDIO_DATA_DIR")
                .map(PathBuf::from)
                .map_or_else(|| app.path().app_local_data_dir(), Ok)?;
            std::fs::create_dir_all(&data_dir)?;
            let fixtures = if cfg!(debug_assertions) {
                PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../fixtures")
            } else {
                app.path().resource_dir()?.join("fixtures")
            };
            app.manage(Arc::new(Core {
                settings: Settings {
                    executable,
                    database: data_dir.join("studio.sqlite3"),
                    fixtures,
                },
                process: Mutex::new(None),
            }));
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![bess_request, import_step_file, save_cad_report])
        .run(tauri::generate_context!())
        .expect("failed to start BESS Design Studio");
}
