using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
namespace DnaWorkbench
{
    public class StartupContext
    {
        public Process Server
        {
            get; set;
        }
        public string Url
        {
            get; set;
        }
        public string Python
        {
            get; set;
        }
        public string LinuxStatus
        {
            get; set;
        }
        public StartupContext()
        {
            Url = "";
            Python = "";
            LinuxStatus = "Not started";
        }
    }
    public static class PortableEnvironment
    {
#if DNA_WINDOWS_ARM64
        public const string WindowsArchitecture = "arm64";
        public const string PythonFolder = "Python-arm64";
        public const string PythonVersionFolder = "cpython-3.14.11-arm64";
#else
        public const string WindowsArchitecture = "x64";
        public const string PythonFolder = "Python";
        public const string PythonVersionFolder = "cpython-3.14.11-amd64";
#endif
        public static void Configure()
        {
            LegacyLayout.Migrate(AppDomain.CurrentDomain.BaseDirectory);
            string root = Path.GetFullPath(AppDomain.CurrentDomain.BaseDirectory), basePath = Path.Combine(root, "DNA_Software", "UserData");
            if (String.IsNullOrEmpty(Environment.GetEnvironmentVariable("DNA_SHARED_LOCALAPPDATA")))
                Environment.SetEnvironmentVariable("DNA_SHARED_LOCALAPPDATA", Environment.GetEnvironmentVariable("LOCALAPPDATA"));
            var paths = new Dictionary<string, string> { { "TEMP", "Temp" }, { "TMP", "Temp" }, { "TMPDIR", "Temp" }, { "XDG_CACHE_HOME", "Cache" }, { "XDG_DATA_HOME", "Data" }, { "XDG_CONFIG_HOME", "Config" }, { "PIP_CACHE_DIR", "Cache/pip" }, { "UV_CACHE_DIR", "Cache/uv" }, { "HF_HOME", "Cache/huggingface" }, { "TORCH_HOME", "Cache/torch" }, { "MPLCONFIGDIR", "Cache/matplotlib" }, { "npm_config_cache", "Cache/npm" }, { "APPDATA", "AppData/Roaming" }, { "LOCALAPPDATA", "AppData/Local" }, { "JUPYTER_CONFIG_DIR", "Jupyter/config" }, { "JUPYTER_DATA_DIR", "Jupyter/data" }, { "JUPYTER_RUNTIME_DIR", "Jupyter/runtime" } };
            foreach (var pair in paths)
            {
                string path = Path.GetFullPath(Path.Combine(basePath, pair.Value));
                Directory.CreateDirectory(path);
                Environment.SetEnvironmentVariable(pair.Key, path);
            }
            Environment.SetEnvironmentVariable("DNA_SUITE_ROOT", root);
            Environment.SetEnvironmentVariable("DNA_WORKBENCH_WINDOWS_ARCH", WindowsArchitecture);
            Environment.SetEnvironmentVariable("PYTHONNOUSERSITE", "1");
            Environment.CurrentDirectory = root;
        }
    }
    public static class BootstrapPayload
    {
        const string StateDirectory = "DNA_Software/UserData/Launcher";
        static readonly string[] ManagedPrefixes = { "DNA_Software/Launcher/", "DNA_Software/Start/", "Samples/", "apps/", "crates/", "bin/" };
        static readonly string[] ManagedRootFiles = { "DNA.cmd", "Cargo.toml", "Cargo.lock", "requirements-desktop.txt",
            "Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll", "WebView2Loader.dll" };

        public static void Ensure()
        {
            using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("DNA.Core.zip"))
            {
                if (stream != null)
                    Apply(AppDomain.CurrentDomain.BaseDirectory, stream);
            }
        }

        static string CheckedPath(string root, string relative)
        {
            var parts = relative.Split('/');
            if (parts.Any(part => part.Length == 0 || part == "." || part == ".." ||
                    part.EndsWith(".", StringComparison.Ordinal) || part.EndsWith(" ", StringComparison.Ordinal) ||
                    part.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0 ||
                    System.Text.RegularExpressions.Regex.IsMatch(part, @"^(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(\.|$)", System.Text.RegularExpressions.RegexOptions.IgnoreCase | System.Text.RegularExpressions.RegexOptions.CultureInvariant)))
                throw new InvalidDataException("Invalid application payload path.");

            string path = root;
            foreach (string part in parts)
            {
                path = Path.Combine(path, part);
                try
                {
                    if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
                        throw new IOException("Application update path contains a junction or symbolic link: " + relative);
                }
                catch (FileNotFoundException) { }
                catch (DirectoryNotFoundException) { }
            }
            return path;
        }

        static bool IsManagedFile(string name)
        {
            return ManagedPrefixes.Any(prefix => name.StartsWith(prefix, StringComparison.OrdinalIgnoreCase)) ||
                ManagedRootFiles.Contains(name, StringComparer.OrdinalIgnoreCase);
        }

        static void ReplaceFile(string pending, string target)
        {
            try
            {
                if (File.Exists(target))
                    File.Replace(pending, target, null);
                else
                    File.Move(pending, target);
            }
            catch (IOException error)
            {
                throw new IOException("Could not activate application file: " + target, error);
            }
        }

        static void WriteAtomically(string target, Action<Stream> write)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(target));
            string pending = Path.Combine(Path.GetDirectoryName(target), ".dna-update-" + Path.GetRandomFileName());
            bool owned = false;
            try
            {
                using (var output = new FileStream(pending, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                {
                    owned = true;
                    write(output);
                }
                ReplaceFile(pending, target);
            }
            finally
            {
                if (owned && File.Exists(pending))
                    File.Delete(pending);
            }
        }

        static bool SameFile(ZipArchiveEntry entry, string path, SHA256 digest)
        {
            using (var existing = File.OpenRead(path))
            {
                if (existing.Length != entry.Length)
                    return false;
                using (var packaged = entry.Open())
                    return digest.ComputeHash(existing).SequenceEqual(digest.ComputeHash(packaged));
            }
        }

        internal static void Apply(string root, Stream payload)
        {
            root = Path.GetFullPath(root);
            string marker = CheckedPath(root, StateDirectory + "/app-payload.sha256");
            string lockPath = CheckedPath(root, StateDirectory + "/app-payload.lock");
            Directory.CreateDirectory(Path.GetDirectoryName(marker));

            using (var updateLock = new FileStream(lockPath, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None))
            using (var digest = SHA256.Create())
            {
                long initialPosition = payload.Position;
                string hash = BitConverter.ToString(digest.ComputeHash(payload)).Replace("-", "");
                payload.Position = initialPosition;
                bool update = !File.Exists(marker) || !String.Equals(File.ReadAllText(marker), hash, StringComparison.OrdinalIgnoreCase);
                string backup = "DNA_Software/Backups/App/" + DateTime.Now.ToString("yyMMddHHmmss", System.Globalization.CultureInfo.InvariantCulture)
                    + "_" + Path.GetRandomFileName();
                using (var archive = new ZipArchive(payload, ZipArchiveMode.Read, true))
                {
                    var entries = new List<KeyValuePair<ZipArchiveEntry, string>>();
                    var targets = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                    foreach (var entry in archive.Entries)
                    {
                        if (entry.FullName.EndsWith("/", StringComparison.Ordinal))
                            continue;
                        if (!IsManagedFile(entry.FullName))
                            throw new InvalidDataException("Unexpected application payload file: " + entry.FullName);
                        string target = CheckedPath(root, entry.FullName);
                        if (!targets.Add(target) || Directory.Exists(target))
                            throw new InvalidDataException("Conflicting application payload path: " + entry.FullName);
                        entries.Add(new KeyValuePair<ZipArchiveEntry, string>(entry, target));
                    }
                    foreach (var entry in entries)
                    {
                        for (string parent = Path.GetDirectoryName(entry.Value); parent != null; parent = Path.GetDirectoryName(parent))
                            if (targets.Contains(parent))
                                throw new InvalidDataException("An application payload file also has child files.");
                    }

                    var applied = new List<KeyValuePair<string, string>>();
                    try
                    {
                        foreach (var item in entries)
                        {
                            bool exists = File.Exists(item.Value);
                            if (exists && (!update || SameFile(item.Key, item.Value, digest)))
                                continue;
                            string saved = null;
                            if (exists)
                            {
                                saved = CheckedPath(root, backup + "/" + item.Key.FullName);
                                Directory.CreateDirectory(Path.GetDirectoryName(saved));
                                File.Copy(item.Value, saved, false);
                            }
                            WriteAtomically(item.Value, output =>
                            {
                                using (var input = item.Key.Open())
                                    input.CopyTo(output);
                            });
                            applied.Add(new KeyValuePair<string, string>(item.Value, saved));
                        }
                        if (update)
                            WriteAtomically(marker, output =>
                            {
                                byte[] bytes = Encoding.ASCII.GetBytes(hash);
                                output.Write(bytes, 0, bytes.Length);
                            });
                    }
                    catch (Exception failure)
                    {
                        var rollbackErrors = new List<Exception>();
                        for (int i = applied.Count - 1; i >= 0; i--)
                        {
                            try
                            {
                                if (applied[i].Value == null)
                                    File.Delete(applied[i].Key);
                                else
                                    ReplaceFile(applied[i].Value, applied[i].Key);
                            }
                            catch (Exception rollbackError)
                            {
                                rollbackErrors.Add(rollbackError);
                            }
                        }
                        if (rollbackErrors.Count != 0)
                        {
                            rollbackErrors.Insert(0, failure);
                            throw new AggregateException("Application update rollback was incomplete.", rollbackErrors);
                        }
                        throw;
                    }
                }
            }
        }
    }
    public class StartupScreen : Form
    {
        readonly string root = AppDomain.CurrentDomain.BaseDirectory; readonly JavaScriptSerializer json = new JavaScriptSerializer(); readonly ListView rows; readonly Label status; readonly Button setup, proceed; readonly ComboBox profile; readonly CheckBox linux, host; bool busy; public StartupContext Context
        {
            get; private set;
        }
        bool transferred; readonly bool manual; string language; string L(string english)
        {
            return NativeLocale.Text(english, language);
        }
        static string Q(string s)
        {
            return "\"" + s.Replace("\"", "\\\"") + "\"";
        }
        public StartupScreen(StartupContext context = null, bool stay = false)
        {
            Context = context ?? new StartupContext();
            transferred = context != null;
            manual = stay;
            try
            {
                string config = Path.Combine(root, "DNA_Software", "UserData", "Launcher", "appearance.json");
                if (File.Exists(config))
                    language = Convert.ToString(json.Deserialize<Dictionary<string, object>>(File.ReadAllText(config))["language"], System.Globalization.CultureInfo.InvariantCulture);
            }
            catch { }
            if (language == "ar" || language == "fa" || language == "ur")
            {
                RightToLeft = RightToLeft.Yes;
                RightToLeftLayout = true;
            }
            Text = L("DNA Workbench · Startup check");
            ClientSize = new Size(690, 470);
            StartPosition = FormStartPosition.CenterScreen;
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            Font = new Font("Segoe UI", 10);
            BackColor = Color.White;
            var title = new Label { Text = L("Preparing DNA Workbench"), Font = new Font("Segoe UI", 19, FontStyle.Bold), Bounds = new Rectangle(24, 20, 640, 44) };
            Controls.Add(title);
            rows = new ListView { View = View.Details, FullRowSelect = true, Bounds = new Rectangle(24, 80, 640, 190), HeaderStyle = ColumnHeaderStyle.Nonclickable };
            rows.Columns.Add(L("Component"), 170);
            rows.Columns.Add("Status", 180);
            rows.Columns.Add(L("Details"), 270);
            Controls.Add(rows);
            linux = new CheckBox { Text = L("Start Ubuntu now (optional)"), Checked = false, Visible = manual, Bounds = new Rectangle(24, 280, 640, 26) };
            Controls.Add(linux);
            profile = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, Visible = manual, Bounds = new Rectangle(24, 319, 220, 30) };
            profile.Items.AddRange(new object[] { "Core", "Linux", "Tools", "References", "Sources" });
            profile.SelectedIndex = 0;
            Controls.Add(profile);
            host = new CheckBox { Text = L("Set up WSL host if needed"), Visible = manual, Bounds = new Rectangle(255, 320, 390, 30) };
            Controls.Add(host);
            setup = new Button { Text = L("Set up / repair"), Bounds = new Rectangle(24, 365, 220, 38) };
            setup.Click += async delegate { await Install(); };
            Controls.Add(setup);
            proceed = new Button { Text = L("Open app"), Bounds = new Rectangle(420, 365, 245, 38), Enabled = false };
            proceed.Click += delegate
            {
                if (Context.Server != null && !Context.Server.HasExited)
                {
                    transferred = true;
                    DialogResult = DialogResult.OK;
                    Close();
                }
            };
            Controls.Add(proceed);
            status = new Label { Bounds = new Rectangle(24, 415, 640, 46), Text = L("Starting checks …") };
            Controls.Add(status);
            Shown += async delegate { await Check(); };
            FormClosed += delegate
            {
                if (!transferred)
                    StopStartupServer();
            };
        }
        void StopStartupServer()
        {
            var server = Context.Server;
            Context.Server = null;
            Context.Url = "";
            if (server == null)
                return;
            try { server.StandardInput.Close(); }
            catch (InvalidOperationException) { }
            catch (IOException) { }
            finally { server.Dispose(); }
        }
        void Row(string name, string value, string note)
        {
            if (IsDisposed || Disposing)
                return;
            var row = rows.Items.Cast<ListViewItem>().FirstOrDefault(r => r.Text == name);
            if (row == null)
            {
                row = new ListViewItem(name);
                row.SubItems.Add("");
                row.SubItems.Add("");
                rows.Items.Add(row);
            }
            row.SubItems[1].Text = value;
            row.SubItems[2].Text = note;
            row.ForeColor = value.StartsWith("✓", StringComparison.Ordinal) ? Color.SeaGreen : value.StartsWith(L("Missing"), StringComparison.Ordinal) ? Color.Firebrick : Color.FromArgb(70, 95, 115);
            try
            {
                string directory = Path.Combine(root, "DNA_Software", "UserData", "Launcher");
                Directory.CreateDirectory(directory);
                var data = rows.Items.Cast<ListViewItem>().Select(r => new Dictionary<string, string> { { "component", r.Text }, { "status", r.SubItems[1].Text }, { "detail", r.SubItems[2].Text } }).ToArray();
                File.WriteAllText(Path.Combine(directory, "start-status.json"), json.Serialize(data), new UTF8Encoding(false));
            }
            catch { }
        }
        async Task Check()
        {
            if (busy)
                return;
            busy = true;
            setup.Enabled = false;
            proceed.Enabled = false;
            try
            {
                Row(L("App directory"), "✓ " + Path.GetPathRoot(root), root);
                var hostProbe = Task.Run(() =>
                {
                    try
                    {
                        var si = new ProcessStartInfo("powershell.exe", "-NoProfile -ExecutionPolicy Bypass -File " + Q(Path.Combine(root, "DNA_Software", "Launcher", "portable-check.ps1")) + " -Root " + Q(Path.Combine(root, "."))) { UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true };
                        using (var process = Process.Start(si))
                        {
                            var output = process.StandardOutput.ReadToEndAsync();
                            var error = process.StandardError.ReadToEndAsync();
                            if (!process.WaitForExit(3500))
                            {
                                try { process.Kill(); }
                                catch (InvalidOperationException) { }
                                return null;
                            }
                            return process.ExitCode == 0 ? new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(output.Result) : null;
                        }
                    }
                    catch { return null; }
                });
                var probeDone = await Task.WhenAny(hostProbe, Task.Delay(4000));
                if (IsDisposed || Disposing)
                    return;
                var probe = probeDone == hostProbe ? hostProbe.Result : null;
                object ready, diskPath;
                if (probe != null && probe.TryGetValue("wsl_host_ready", out ready) && ready is bool && probe.TryGetValue("disk", out diskPath))
                    Row("WSL-Host", (bool)ready ? L("✓ present") : L("Optional setup"), Convert.ToString(diskPath, System.Globalization.CultureInfo.InvariantCulture));
                else
                    Row("WSL-Host", L("Checking / optional"), L("PowerShell check does not block startup"));

                object referenceStorage;
                if (probe != null && probe.TryGetValue("reference_storage", out referenceStorage))
                {
                    var reference = referenceStorage as Dictionary<string, object>;
                    object detail;
                    if (reference != null && reference.TryGetValue("error", out detail))
                        Row(L("References"), L("Error"), Convert.ToString(detail, System.Globalization.CultureInfo.InvariantCulture));
                    else if (reference != null && reference.TryGetValue("target", out detail))
                        Row(L("References"), L("✓ ready"), Convert.ToString(detail, System.Globalization.CultureInfo.InvariantCulture));
                }

                string basePython = Path.Combine(root, "DNA_Software", "Windows", PortableEnvironment.PythonFolder);
                string interpreter = Path.Combine(basePython, PortableEnvironment.PythonVersionFolder, "python.exe");
                Context.Python = File.Exists(interpreter) ? interpreter : null;
                if (Context.Python == null)
                {
                    Row("Python", L("Missing"), L("Install Core"));
                    status.Text = L("First setup: Core installs portable Python and the interface beside the EXE.");
                    return;
                }
                Row("Python", L("✓ present"), Context.Python);
#if DNA_WINDOWS_ARM64
                string webViewVersion;
                try { webViewVersion = Microsoft.Web.WebView2.Core.CoreWebView2Environment.GetAvailableBrowserVersionString(); }
                catch (Microsoft.Web.WebView2.Core.WebView2RuntimeNotFoundException) { webViewVersion = null; }
                if (String.IsNullOrEmpty(webViewVersion))
                {
                    Row(L("App interface"), L("Missing"), "Microsoft Edge WebView2 Evergreen Runtime (ARM64)");
                    status.Text = "Install the Microsoft Edge WebView2 Evergreen Runtime for ARM64, then restart DNA Workbench.";
                    return;
                }
                Row(L("App interface"), L("✓ present"), webViewVersion);
#else
                string runtime = Path.Combine(root, "DNA_Software", "Windows", "WebView2Runtime");
                bool found = Directory.Exists(runtime) && Directory.GetFiles(runtime, "msedgewebview2.exe", SearchOption.AllDirectories).Length > 0;
                Row(L("App interface"), found ? L("✓ portable runtime") : L("Missing"), L("Install Core if no runtime is present"));
                if (!found)
                {
                    status.Text = L("Portable interface missing: install Core.");
                    return;
                }
#endif
                if (Context.Server == null || Context.Server.HasExited || String.IsNullOrEmpty(Context.Url))
                {
                    StopStartupServer();
                    string folder = Path.Combine(root, "DNA_Software", "UserData", "Launcher", "Sitzungen", Guid.NewGuid().ToString("N"));
                    Directory.CreateDirectory(folder);
                    string info = Path.Combine(folder, "service.json");
                    var si = new ProcessStartInfo(Context.Python, Q(Path.Combine(root, "DNA_Software", "Launcher", "family.py")) + " --embedded " + Q(info)) { UseShellExecute = false, CreateNoWindow = true, RedirectStandardInput = true, RedirectStandardError = true, WorkingDirectory = root };
                    si.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
                    si.EnvironmentVariables["PYTHONNOUSERSITE"] = "1";
                    Context.Server = new Process { StartInfo = si };
                    Context.Server.ErrorDataReceived += delegate (object s, DataReceivedEventArgs e)
                    {
                        if (e.Data != null)
                            try
                            {
                                File.AppendAllText(Path.Combine(folder, "dienst.log"), e.Data + Environment.NewLine);
                            }
                            catch { }
                    };
                    Context.Server.Start();
                    Context.Server.BeginErrorReadLine();
                    Row(L("Local data service"), L("Starting …"), L("Loopback only: 127.0.0.1"));
                    for (int i = 0; i < 150 && !File.Exists(info); i++)
                    {
                        if (Context.Server.HasExited)
                            throw new InvalidOperationException(L("Local service failed. See ") + folder);
                        await Task.Delay(100);
                        if (IsDisposed || Disposing)
                            return;
                    }
                    if (!File.Exists(info))
                        throw new InvalidOperationException(L("Local service did not respond."));
                    Context.Url = Convert.ToString(json.Deserialize<Dictionary<string, object>>(File.ReadAllText(info))["url"], System.Globalization.CultureInfo.InvariantCulture);
                    if (String.IsNullOrEmpty(Context.Url))
                        throw new InvalidOperationException(L("Local service did not respond."));
                }
                Row(L("Local data service"), L("✓ ready"), Context.Url);
                Row(L("Optional tools"), L("On demand"), "OpenCRAVAT, Gramps Web, HaploGrep");
                string disk = Path.Combine(root, "DNA_Linux", "DNA-SSD", "ext4.vhdx");
                if (linux.Checked && File.Exists(disk))
                {
                    Row("Ubuntu / WSL", L("Starting …"), L("Up to 6 seconds before opening the app"));
                    var task = Task.Run(() => ProbeLinux());
                    var result = await Task.WhenAny(task, Task.Delay(6000));
                    Context.LinuxStatus = result == task ? task.Result : L("Starting in background");
                    Row("Ubuntu / WSL", Context.LinuxStatus, L("Unneeded desktop tools are not started"));
                }
                else
                {
                    Context.LinuxStatus = File.Exists(disk) ? L("Not requested") : L("Missing / optional");
                    Row("Ubuntu / WSL", Context.LinuxStatus, L("Linux mode installs Ubuntu beside the EXE"));
                }
                if (IsDisposed || Disposing)
                    return;
                status.Text = L("App ready. Optional tools do not block startup.");
                proceed.Enabled = true;
                if (!manual && (!linux.Checked || File.Exists(disk)))
                {
                    transferred = true;
                    DialogResult = DialogResult.OK;
                    Close();
                }
                else
                {
                    profile.SelectedItem = "Linux";
                    status.Text = L("Core ready. Set up Linux when needed or continue without it.");
                }
            }
            catch (Exception e)
            {
                StopStartupServer();
                if (!IsDisposed && !Disposing)
                {
                    status.Text = e.Message;
                    Row(L("Startup check"), L("Error"), e.Message);
                }
            }
            finally { busy = false; if (!IsDisposed && !Disposing) setup.Enabled = true; }
        }
        static int WslCommand(string arguments)
        {
            var si = new ProcessStartInfo("wsl.exe", arguments) { UseShellExecute = false, CreateNoWindow = true, RedirectStandardError = true, RedirectStandardOutput = true };
            using (var p = Process.Start(si))
            {
                p.BeginOutputReadLine();
                p.BeginErrorReadLine();
                if (!p.WaitForExit(25000))
                {
                    p.Kill();
                    return -1;
                }
                return p.ExitCode;
            }
        }
        string ProbeLinux()
        {
            try
            {
                string script = Path.Combine(root, "DNA_Software", "Start", "DNA.ps1");
                var si = new ProcessStartInfo("powershell.exe", "-NoProfile -ExecutionPolicy Bypass -File " + Q(script) + " -Action Start") { UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true };
                using (var p = Process.Start(si))
                {
                    var output = p.StandardOutput.ReadToEndAsync();
                    var error = p.StandardError.ReadToEndAsync();
                    p.WaitForExit();
                    return p.ExitCode == 0 ? L("✓ ready") : L("Check PowerShell setup");
                }
            }
            catch { return L("WSL host not ready"); }
        }
        async Task Install()
        {
            if (busy)
                return;
            busy = true;
            setup.Enabled = false;
            proceed.Enabled = false;
            status.Text = L("Setup running. Downloads and checksums are logged.");
            try
            {
                string args = "-NoProfile -ExecutionPolicy Bypass -File " + Q(Path.Combine(root, "DNA_Software", "Launcher", "setup.ps1")) + " -Root " + Q(Path.Combine(root, ".")) + " -Mode " + profile.Text + (host.Checked ? " -InstallWslHost" : "");
                var si = new ProcessStartInfo("powershell.exe", args) { UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true };
                using (var process = Process.Start(si))
                {
                    var output = process.StandardOutput.ReadToEndAsync();
                    var error = process.StandardError.ReadToEndAsync();
                    await Task.Run(() => process.WaitForExit());
                    string text = await output;
                    string failure = await error;
                    string logs = Path.Combine(root, "DNA_Software", "Logs", "Setup");
                    Directory.CreateDirectory(logs);
                    File.WriteAllText(Path.Combine(logs, "einrichtung.log"), text + failure);
                    if (process.ExitCode != 0)
                        throw new InvalidOperationException(L("Setup incomplete. See DNA_Software/Logs/Setup/einrichtung.log"));
                }
            }
            catch (Exception e)
            {
                if (!IsDisposed && !Disposing)
                {
                    status.Text = e.Message;
                    setup.Enabled = true;
                }
                return;
            }
            finally { busy = false; }
            if (!IsDisposed && !Disposing)
                await Check();
        }
    }
}
