import RecordsSection from "@/pages/admin/RecordsSection";

const columns = [
  { key: "name", label: "Visitor", render: (r) => (<div><p className="font-semibold text-ink">{r.name}</p><p className="text-xs text-smoke">{r.email || "—"}</p></div>) },
  { key: "phone", label: "Phone", render: (r) => (r.phone ? <a href={`tel:${r.phone}`} className="text-smoke underline hover:text-ink">{r.phone}</a> : <span className="text-smoke">—</span>) },
  { key: "message", label: "Message", render: (r) => <span className="block max-w-md truncate text-smoke">{r.subject ? `${r.subject} — ` : ""}{r.message || "—"}</span> },
  { key: "received", label: "Received (IST)", render: (r) => <span className="whitespace-nowrap text-smoke">{new Date(r.submitted_at || r.created_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", hour12: true })}</span> },
];

const detailRows = (r) => [
  ["Name", r.name],
  ["Phone", r.phone],
  ["Email", r.email],
  ["Subject", r.subject],
  ["Message", r.message],
  ["Email alert", r.alert_status ? r.alert_status.charAt(0).toUpperCase() + r.alert_status.slice(1) : ""],
  ["Reference", r.submission_id ? String(r.submission_id).slice(0, 18) : String(r.id).slice(0, 18)],
];

export default function EnquiriesView() {
  return (
    <RecordsSection
      endpoint="enquiries"
      title="Enquiry Management"
      description="Every enquiry submitted through the Contact Us page. Track each one from New to Contacted to Resolved."
      statusOptions={["New", "Contacted", "Resolved"]}
      searchPlaceholder="Search name, phone, email or message"
      columns={columns}
      detailRows={detailRows}
      rowTitle={(r) => r.name}
    />
  );
}
