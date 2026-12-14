import RecordsSection from "@/pages/admin/RecordsSection";

const columns = [
  { key: "name", label: "Patient", render: (r) => (<div><p className="font-semibold text-ink">{r.name}</p><p className="text-xs text-smoke">{r.email || "—"}</p></div>) },
  { key: "phone", label: "Phone", render: (r) => (r.phone ? <a href={`tel:${r.phone}`} className="text-smoke underline hover:text-ink">{r.phone}</a> : <span className="text-smoke">—</span>) },
  { key: "concern", label: "Service / Concern", render: (r) => <span className="text-smoke">{r.concern || "—"}</span> },
  { key: "preferred", label: "Preferred", render: (r) => (<div><p className="text-smoke">{r.preferred_date || "—"}</p><p className="text-xs text-smoke">{r.preferred_session || ""}</p></div>) },
  { key: "received", label: "Received (IST)", render: (r) => <span className="whitespace-nowrap text-smoke">{new Date(r.submitted_at || r.created_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", hour12: true })}</span> },
];

const detailRows = (r) => [
  ["Name", r.name],
  ["Phone", r.phone],
  ["Email", r.email],
  ["Service / Concern", r.concern],
  ["Preferred date", r.preferred_date],
  ["Session", r.preferred_session],
  ["Message", r.message],
  ["Consent given", r.consent ? "Yes" : ""],
  ["Email alert", r.alert_status ? r.alert_status.charAt(0).toUpperCase() + r.alert_status.slice(1) : ""],
  ["Reference", r.submission_id ? String(r.submission_id).slice(0, 18) : String(r.id).slice(0, 18)],
];

export default function AppointmentsView() {
  return (
    <RecordsSection
      endpoint="appointments"
      title="Appointment Management"
      description="Every appointment request submitted through the clinic website. Update the status as you confirm, complete or cancel each visit."
      statusOptions={["Pending", "Confirmed", "Completed", "Cancelled"]}
      searchPlaceholder="Search name, phone, email or concern"
      columns={columns}
      detailRows={detailRows}
      rowTitle={(r) => r.name}
    />
  );
}
