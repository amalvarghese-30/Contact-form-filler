import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  Copy,
  ExternalLink,
  FlaskConical,
  Mail,
  RefreshCw,
  Send,
  Settings2,
  Trash2,
} from "lucide-react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

interface TestCaseItem {
  id: string;
  name: string;
  description: string;
  path: string;
  expected_outcome: string;
}

interface TestLabSubmission {
  id: number;
  test_case: string;
  page_url: string;
  recipient_email: string;
  payload: Record<string, unknown>;
  email_status: string;
  email_error: string;
  created_at: string;
}

interface TestLabConfigResponse {
  recipient_email: string;
  smtp_host: string;
  smtp_port: number;
  smtp_user: string;
  smtp_password_set: boolean;
  smtp_use_tls: boolean;
  from_email: string;
  updated_at: string | null;
  cases: TestCaseItem[];
}

export function TestLabPage() {
  const queryClient = useQueryClient();
  const origin = typeof window !== "undefined" ? window.location.origin : "";

  const [recipientEmail, setRecipientEmail] = React.useState("");
  const [showSmtp, setShowSmtp] = React.useState(false);
  const [smtpHost, setSmtpHost] = React.useState("");
  const [smtpPort, setSmtpPort] = React.useState("587");
  const [smtpUser, setSmtpUser] = React.useState("");
  const [smtpPassword, setSmtpPassword] = React.useState("");
  const [fromEmail, setFromEmail] = React.useState("");
  const [smtpUseTls, setSmtpUseTls] = React.useState(true);

  const { data: configData } = useQuery<TestLabConfigResponse>({
    queryKey: ["test-lab-config"],
    queryFn: () => api.getTestLabConfig(),
  });

  React.useEffect(() => {
    if (!configData) return;
    setRecipientEmail(configData.recipient_email || "");
    setSmtpHost(configData.smtp_host || "");
    setSmtpPort(String(configData.smtp_port || 587));
    setSmtpUser(configData.smtp_user || "");
    setFromEmail(configData.from_email || "");
    setSmtpUseTls(Boolean(configData.smtp_use_tls));
  }, [configData]);

  const {
    data: submissionsData,
    isFetching: isRefreshing,
    refetch: refetchSubmissions,
  } = useQuery<{
    total: number;
    items: TestLabSubmission[];
    case_counts: Record<string, { count: number; last_triggered_at: string | null }>;
  }>({
    queryKey: ["test-lab-submissions"],
    queryFn: () => api.listTestLabSubmissions(50, 0),
    refetchInterval: 5000,
  });

  const saveMutation = useMutation({
    mutationFn: () =>
      api.updateTestLabConfig({
        recipient_email: recipientEmail.trim(),
        smtp_host: smtpHost.trim(),
        smtp_port: Number(smtpPort) || 587,
        smtp_user: smtpUser.trim(),
        smtp_password: smtpPassword || undefined,
        smtp_use_tls: smtpUseTls,
        from_email: fromEmail.trim(),
      }),
    onSuccess: () => {
      setSmtpPassword("");
      queryClient.invalidateQueries({ queryKey: ["test-lab-config"] });
      toast.success("Test Lab email settings saved");
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const testEmailMutation = useMutation({
    mutationFn: () => api.sendTestLabTestEmail(recipientEmail.trim() || undefined),
    onSuccess: (res: { ok: boolean; email_status: string; detail: string }) => {
      if (res.ok) {
        toast.success(res.detail || "Test email sent");
      } else {
        toast.warning(res.detail || `Status: ${res.email_status}`);
      }
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const clearMutation = useMutation({
    mutationFn: () => api.clearTestLabSubmissions(),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["test-lab-submissions"] });
      toast.success("Test Lab submission log cleared");
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const cases = configData?.cases || [];
  const caseCounts = submissionsData?.case_counts || {};
  const submissions = submissionsData?.items || [];

  const copyText = async (text: string, label: string) => {
    try {
      if (window.isSecureContext && navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(text);
        toast.success(`Copied ${label}`);
        return;
      }
    } catch {
      // Fall through to legacy execCommand copy on HTTP origins
    }

    try {
      const textarea = document.createElement("textarea");
      textarea.value = text;
      textarea.setAttribute("readonly", "");
      textarea.style.position = "fixed";
      textarea.style.top = "-9999px";
      textarea.style.left = "-9999px";
      document.body.appendChild(textarea);
      textarea.focus();
      textarea.select();
      textarea.setSelectionRange(0, text.length);
      const ok = document.execCommand("copy");
      document.body.removeChild(textarea);
      if (ok) {
        toast.success(`Copied ${label}`);
        return;
      }
    } catch {
      // Ignore and show error toast below
    }
    toast.error("Could not copy automatically — please select and copy manually");
  };

  const fullUrlForCase = (path: string) => `${origin}${path}`;

  const copyAllUrls = () => {
    const all = cases.map((c) => fullUrlForCase(c.path)).join("\n");
    copyText(all, "all 7 test URLs");
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900 flex items-center gap-2">
            <FlaskConical className="h-6 w-6 text-indigo-600" />
            Test Lab — Multi-Type Form Suite
          </h1>
          <p className="text-sm text-slate-500 mt-1">
            Controlled test pages to verify form discovery, navigation, iframe/JS handling, CAPTCHA detection, and email alerts.
          </p>
        </div>
        <Button onClick={copyAllUrls} variant="default" className="gap-2">
          <Copy className="h-4 w-4" />
          Copy All 7 Test URLs
        </Button>
      </div>

      {/* Email Configuration */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base flex items-center gap-2">
            <Mail className="h-4 w-4 text-indigo-600" />
            Notification Email Settings
          </CardTitle>
          <CardDescription>
            Set the recipient email address to receive alerts whenever any test form is triggered (or append{" "}
            <code className="text-xs bg-slate-100 px-1.5 py-0.5 rounded">?email=you@example.com</code> to any test URL).
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-col sm:flex-row gap-3 items-end">
            <div className="flex-1 w-full space-y-1.5">
              <label htmlFor="recipientEmail" className="text-sm font-medium text-slate-700 block">
                Target Recipient Email
              </label>
              <Input
                id="recipientEmail"
                type="email"
                placeholder="guide@example.com"
                value={recipientEmail}
                onChange={(e) => setRecipientEmail(e.target.value)}
              />
            </div>
            <div className="flex gap-2">
              <Button onClick={() => saveMutation.mutate()} disabled={saveMutation.isPending}>
                {saveMutation.isPending ? "Saving..." : "Save Email"}
              </Button>
              <Button
                variant="outline"
                onClick={() => testEmailMutation.mutate()}
                disabled={testEmailMutation.isPending}
                className="gap-1.5"
              >
                <Send className="h-3.5 w-3.5" />
                {testEmailMutation.isPending ? "Sending..." : "Send Test Email"}
              </Button>
              <Button
                variant="ghost"
                onClick={() => setShowSmtp((s) => !s)}
                className="gap-1.5"
              >
                <Settings2 className="h-4 w-4" />
                {showSmtp ? "Hide SMTP" : "SMTP Settings"}
              </Button>
            </div>
          </div>

          {showSmtp && (
            <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-4 space-y-3">
              <p className="text-xs text-slate-600">
                Optional: configure external SMTP (e.g. Gmail App Password, Brevo, Mailtrap) for guaranteed inbox delivery. Without SMTP, triggers are still logged in the live inbox table below.
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div className="space-y-1">
                  <label htmlFor="smtpHost" className="text-sm font-medium text-slate-700 block">SMTP Host</label>
                  <Input
                    id="smtpHost"
                    placeholder="smtp.gmail.com"
                    value={smtpHost}
                    onChange={(e) => setSmtpHost(e.target.value)}
                  />
                </div>
                <div className="space-y-1">
                  <label htmlFor="smtpPort" className="text-sm font-medium text-slate-700 block">SMTP Port</label>
                  <Input
                    id="smtpPort"
                    type="number"
                    placeholder="587"
                    value={smtpPort}
                    onChange={(e) => setSmtpPort(e.target.value)}
                  />
                </div>
                <div className="space-y-1">
                  <label htmlFor="fromEmail" className="text-sm font-medium text-slate-700 block">From Email (optional)</label>
                  <Input
                    id="fromEmail"
                    type="email"
                    placeholder="alerts@yourdomain.com"
                    value={fromEmail}
                    onChange={(e) => setFromEmail(e.target.value)}
                  />
                </div>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 items-end">
                <div className="space-y-1">
                  <label htmlFor="smtpUser" className="text-sm font-medium text-slate-700 block">SMTP Username</label>
                  <Input
                    id="smtpUser"
                    placeholder="you@gmail.com"
                    value={smtpUser}
                    onChange={(e) => setSmtpUser(e.target.value)}
                  />
                </div>
                <div className="space-y-1">
                  <label htmlFor="smtpPassword" className="text-sm font-medium text-slate-700 block">
                    SMTP Password {configData?.smtp_password_set ? "(saved — leave blank to keep)" : ""}
                  </label>
                  <Input
                    id="smtpPassword"
                    type="password"
                    placeholder="••••••••••••"
                    value={smtpPassword}
                    onChange={(e) => setSmtpPassword(e.target.value)}
                  />
                </div>
                <label className="flex items-center gap-2 text-sm text-slate-700 pb-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={smtpUseTls}
                    onChange={(e) => setSmtpUseTls(e.target.checked)}
                    className="rounded border-slate-300"
                  />
                  Use STARTTLS (port 587)
                </label>
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Test Case URLs */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">Test Case URLs ({cases.length})</CardTitle>
          <CardDescription>
            Paste these URLs into a new Campaign (Step 2: Import Additional URLs) to test each form type.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="divide-y divide-slate-200/80 border border-slate-200 rounded-lg overflow-hidden">
            {cases.map((tc) => {
              const url = fullUrlForCase(tc.path);
              const stats = caseCounts[tc.id];
              const outcomeBadge =
                tc.expected_outcome === "success"
                  ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                  : tc.expected_outcome === "captcha"
                    ? "bg-amber-50 text-amber-700 border-amber-200"
                    : "bg-slate-100 text-slate-700 border-slate-200";
              return (
                <div
                  key={tc.id}
                  className="p-4 bg-white flex flex-col md:flex-row md:items-center justify-between gap-3"
                >
                  <div className="space-y-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-sm text-slate-900">{tc.name}</span>
                      <Badge variant="outline" className={outcomeBadge}>
                        Expected: {tc.expected_outcome}
                      </Badge>
                      {stats && stats.count > 0 ? (
                        <Badge className="bg-indigo-50 text-indigo-700 border-indigo-200" variant="outline">
                          <CheckCircle2 className="h-3 w-3 mr-1" />
                          Triggered {stats.count}×
                        </Badge>
                      ) : (
                        <Badge variant="outline" className="text-slate-400 border-slate-200">
                          Not triggered yet
                        </Badge>
                      )}
                    </div>
                    <p className="text-xs text-slate-500">{tc.description}</p>
                    <p className="text-xs font-mono text-indigo-600 truncate">{url}</p>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => copyText(url, tc.name)}
                      className="gap-1.5"
                    >
                      <Copy className="h-3.5 w-3.5" />
                      Copy URL
                    </Button>
                    <a
                      href={url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 rounded-md border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                    >
                      <ExternalLink className="h-3.5 w-3.5" />
                      Open
                    </a>
                  </div>
                </div>
              );
            })}
          </div>
        </CardContent>
      </Card>

      {/* Live Triggered Submissions Inbox */}
      <Card>
        <CardHeader className="pb-3 flex flex-row items-center justify-between">
          <div>
            <CardTitle className="text-base">
              Live Triggered Submissions Log ({submissionsData?.total ?? 0})
            </CardTitle>
            <CardDescription>
              Every test form submission received by the Test Lab endpoints appears here in real time.
            </CardDescription>
          </div>
          <div className="flex gap-2">
            <Button
              size="sm"
              variant="outline"
              onClick={() => refetchSubmissions()}
              disabled={isRefreshing}
              className="gap-1.5"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${isRefreshing ? "animate-spin" : ""}`} />
              Refresh
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={() => clearMutation.mutate()}
              disabled={clearMutation.isPending || submissions.length === 0}
              className="gap-1.5 text-rose-600 hover:text-rose-700"
            >
              <Trash2 className="h-3.5 w-3.5" />
              Clear Log
            </Button>
          </div>
        </CardHeader>
        <CardContent>
          {submissions.length === 0 ? (
            <div className="text-center py-10 text-sm text-slate-500 border border-dashed border-slate-200 rounded-lg">
              No test forms triggered yet. Copy the test URLs above and run a campaign to see results here.
            </div>
          ) : (
            <div className="overflow-x-auto border border-slate-200 rounded-lg">
              <table className="w-full text-sm text-left">
                <thead className="bg-slate-50 text-xs uppercase text-slate-500 border-b border-slate-200">
                  <tr>
                    <th className="px-4 py-2.5">Time</th>
                    <th className="px-4 py-2.5">Test Case</th>
                    <th className="px-4 py-2.5">Recipient Email</th>
                    <th className="px-4 py-2.5">Email Status</th>
                    <th className="px-4 py-2.5">Submitted Fields</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200/80 bg-white">
                  {submissions.map((sub) => (
                    <tr key={sub.id} className="align-top">
                      <td className="px-4 py-3 text-xs text-slate-500 whitespace-nowrap">
                        {sub.created_at}
                      </td>
                      <td className="px-4 py-3 font-medium text-slate-900 whitespace-nowrap">
                        {sub.test_case}
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-600 whitespace-nowrap">
                        {sub.recipient_email || "—"}
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap">
                        <Badge
                          variant="outline"
                          className={
                            sub.email_status === "sent"
                              ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                              : sub.email_status === "failed"
                                ? "bg-rose-50 text-rose-700 border-rose-200"
                                : "bg-slate-100 text-slate-700 border-slate-200"
                          }
                        >
                          {sub.email_status}
                        </Badge>
                        {sub.email_error && (
                          <p className="text-[11px] text-slate-500 mt-1 max-w-[200px] truncate" title={sub.email_error}>
                            {sub.email_error}
                          </p>
                        )}
                      </td>
                      <td className="px-4 py-3 text-xs font-mono text-slate-700 max-w-md break-words">
                        {JSON.stringify(sub.payload)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
