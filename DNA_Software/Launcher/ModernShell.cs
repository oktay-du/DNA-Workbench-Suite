using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using Microsoft.Web.WebView2.WinForms;
namespace DnaWorkbench
{
    public partial class Workbench
    {
        bool modernPickerOpen;

        bool IsModernShell()
        {
            return familyView != null && familyView.Source != null && familyView.Source.AbsolutePath == "/app";
        }
        void ModernMessage(WebView2 view, Dictionary<string, object> request)
        {
            string action = V(request, "action");
            if (action == "suite-pick-file")
            {
                Guid id;
                string requestId = V(request, "requestId");
                if (!Guid.TryParse(requestId, out id))
                    return;
                BeginInvoke(new Action(delegate
                {
                    if (view.IsDisposed || view.CoreWebView2 == null)
                        return;

                    var files = new List<string>();
                    string error = null;
                    if (modernPickerOpen)
                    {
                        error = "A file dialog is already open.";
                    }
                    else
                    {
                        modernPickerOpen = true;
                        try
                        {
                            object folderFlag, multiFlag;
                            bool folder = request.TryGetValue("folder", out folderFlag) && folderFlag is bool && (bool)folderFlag;
                            bool multi = request.TryGetValue("multi", out multiFlag) && multiFlag is bool && (bool)multiFlag;
                            if (folder)
                            {
                                using (var d = new FolderBrowserDialog { Description = "Select local data folder" })
                                    if (d.ShowDialog(this) == DialogResult.OK)
                                        files.Add(d.SelectedPath);
                            }
                            else
                            {
                                using (var d = new OpenFileDialog { Multiselect = multi, Title = "Select local files", Filter = "Files|*.*", CheckFileExists = true, CheckPathExists = true })
                                    if (d.ShowDialog(this) == DialogResult.OK)
                                        files.AddRange(d.FileNames);
                            }
                        }
                        catch (ExternalException) { error = "The file dialog could not open."; }
                        catch (InvalidOperationException) { error = "The file dialog could not open."; }
                        catch (IOException) { error = "The file dialog could not open."; }
                        finally
                        {
                            modernPickerOpen = false;
                        }
                    }

                    if (!view.IsDisposed && view.CoreWebView2 != null)
                    {
                        var reply = new Dictionary<string, object> { { "action", "suite-files" }, { "requestId", requestId }, { "files", files.ToArray() } };
                        if (error != null)
                            reply["error"] = error;
                        view.CoreWebView2.PostWebMessageAsJson(json.Serialize(reply));
                    }
                }));
                return;
            }
            if (action == "suite-native-import")
            {
                BeginInvoke(new Action(async delegate
                {
                    string profile = V(request, "person");
                    if (!String.IsNullOrEmpty(profile))
                    {
                        if (!person.Items.Contains(profile))
                        {
                            if (!System.Text.RegularExpressions.Regex.IsMatch(profile, @"\A[A-Za-z0-9_-]{1,120}\z"))
                                return;
                            string directory = Path.Combine(root, "Profiles", profile);
                            if (!Directory.Exists(directory))
                            {
                                MessageBox.Show(this, "Open an existing profile before importing files.", "DNA Workbench");
                                return;
                            }
                            person.Items.Add(profile);
                        }
                        person.SelectedItem = profile;
                    }
                    await ShowImport(request.ContainsKey("existing") && Convert.ToBoolean(request["existing"], System.Globalization.CultureInfo.InvariantCulture));
                }));
                return;
            }
            if (action == "suite-dependencies")
            {
                var task = catalog.tasks.FirstOrDefault(t => t.id == V(request, "task"));
                if (task != null)
                    BeginInvoke(new Action(async delegate { await EnsureRequirements(task, false); }));
                return;
            }
            if (action == "suite-open-results")
            {
                string pid = V(request, "person"), job = V(request, "job");
                if (!System.Text.RegularExpressions.Regex.IsMatch(pid, "^[A-Za-z0-9_-]+$") || !System.Text.RegularExpressions.Regex.IsMatch(job, "^[A-Za-z0-9_-]+$"))
                    return;
                string path = job.StartsWith("transfer_", StringComparison.Ordinal) ? Path.Combine(root, "DNA_Projects", "ProfileTransfers", job) : Path.Combine(jobsroot, pid, job, "Results");
                if (Directory.Exists(path))
                    Process.Start("explorer.exe", Quote(path));
                return;
            }
            if (action == "suite-open-report")
            {
                string pid = V(request, "person");
                if (!System.Text.RegularExpressions.Regex.IsMatch(pid, "^[A-Za-z0-9_-]+$"))
                    return;
                string file = Path.GetFullPath(V(request, "path"));
                string[] allowed = { ".pdf", ".txt", ".csv", ".tsv", ".json", ".md" };
                string reports = Path.GetFullPath(Path.Combine(root, "Profiles", pid)) + Path.DirectorySeparatorChar;
                string results = Path.GetFullPath(Path.Combine(jobsroot, pid)) + Path.DirectorySeparatorChar;
                if ((file.StartsWith(reports, StringComparison.OrdinalIgnoreCase) || file.StartsWith(results, StringComparison.OrdinalIgnoreCase)) && File.Exists(file) && allowed.Contains(Path.GetExtension(file).ToLowerInvariant()))
                    Process.Start(new ProcessStartInfo(file) { UseShellExecute = true });
                return;
            }
            if (action == "suite-open-root")
                Process.Start("explorer.exe", Quote(root));
            if (action == "suite-open-artifact")
            {
                string pid = V(request, "person"), job = V(request, "job");
                if (!System.Text.RegularExpressions.Regex.IsMatch(pid, "^[A-Za-z0-9_-]+$") || !System.Text.RegularExpressions.Regex.IsMatch(job, "^[A-Za-z0-9_-]+$"))
                    return;
                string basePath = Path.GetFullPath(Path.Combine(jobsroot, pid, job, "Results")) + Path.DirectorySeparatorChar;
                string path = Path.GetFullPath(Path.Combine(basePath, V(request, "file")));
                string[] allowed = { ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".txt", ".csv", ".tsv", ".json", ".md" };
                if (path.StartsWith(basePath, StringComparison.OrdinalIgnoreCase) && File.Exists(path) && allowed.Contains(Path.GetExtension(path).ToLowerInvariant()))
                    Process.Start(new ProcessStartInfo(path) { UseShellExecute = true });
            }
        }
    }
}
