import { Link } from "react-router-dom";
import { Instagram, Facebook, Mail, MapPin, Phone } from "lucide-react";
import { SITE } from "@/lib/siteConfig";
import { Logo } from "./Header";

const QUICK = [
  { to: "/", label: "Home" },
  { to: "/about", label: "About" },
  { to: "/services", label: "Services" },
  { to: "/contact", label: "Contact Us" },
  { to: "/book", label: "Book an Appointment" },
  { to: "/privacy-policy", label: "Privacy Policy" },
  { to: "/terms-and-conditions", label: "Terms & Conditions" },
];

export default function Footer() {
  return (
    <footer className="bg-ink text-ivory/80">
      <div className="container-x grid gap-12 py-16 md:grid-cols-12 lg:py-20">
        <div className="md:col-span-5">
          <Logo light />
          <p className="mt-5 max-w-sm text-sm leading-relaxed text-ivory/60">
            A trusted dermatology clinic in Visakhapatnam offering personalised, evidence-based care for your skin
            and hair — led by Dr. Vasudha Varada, M.D. (Dermatology).
          </p>
          <div className="mt-6 flex items-center gap-3" data-testid="footer-social-icons">
            <a
              href={SITE.instagram}
              target="_blank"
              rel="noopener noreferrer"
              aria-label="Vasudha Skin and Hair Clinic on Instagram"
              data-testid="footer-instagram-link"
              className="inline-flex h-10 w-10 items-center justify-center rounded-full border border-ivory/15 text-ivory/70 transition-colors duration-200 hover:border-gold hover:text-gold"
            >
              <Instagram className="h-4.5 w-4.5" />
            </a>
            <a
              href={SITE.facebook || "#"}
              target={SITE.facebook ? "_blank" : undefined}
              rel="noopener noreferrer"
              aria-label={SITE.facebook ? "Facebook page" : "Facebook page — link coming soon"}
              title={SITE.facebook ? "Facebook" : "Facebook — link to be added"}
              data-testid="footer-facebook-link"
              className={`inline-flex h-10 w-10 items-center justify-center rounded-full border transition-colors duration-200 ${
                SITE.facebook
                  ? "border-ivory/15 text-ivory/70 hover:border-gold hover:text-gold"
                  : "cursor-default border-ivory/10 text-ivory/35"
              }`}
            >
              <Facebook className="h-4.5 w-4.5" />
            </a>
            <a
              href={`mailto:${SITE.email}`}
              aria-label="Email the clinic"
              data-testid="footer-email-link"
              className="inline-flex h-10 w-10 items-center justify-center rounded-full border border-ivory/15 text-ivory/70 transition-colors duration-200 hover:border-gold hover:text-gold"
            >
              <Mail className="h-4.5 w-4.5" />
            </a>
          </div>
        </div>

        <div className="md:col-span-3">
          <h3 className="text-xs font-semibold uppercase tracking-[0.22em] text-gold">Quick Links</h3>
          <ul className="mt-5 space-y-3 text-sm">
            {QUICK.map((q) => (
              <li key={q.to}>
                <Link to={q.to} data-testid={`footer-link-${q.label.toLowerCase().replace(/\s/g, "-")}`} className="transition-colors duration-200 hover:text-gold">
                  {q.label}
                </Link>
              </li>
            ))}
          </ul>
        </div>

        <div className="md:col-span-4">
          <h3 className="text-xs font-semibold uppercase tracking-[0.22em] text-gold">Contact</h3>
          <ul className="mt-5 space-y-4 text-sm">
            <li className="flex gap-3">
              <MapPin className="mt-0.5 h-4 w-4 shrink-0 text-sage" />
              <span className="leading-relaxed">{SITE.addressOneLine}</span>
            </li>
            <li>
              <a href={SITE.phoneHref} data-testid="footer-phone-link" className="flex gap-3 transition-colors hover:text-gold">
                <Phone className="mt-0.5 h-4 w-4 shrink-0 text-sage" />
                {SITE.phoneDisplay}
              </a>
            </li>
            <li>
              <a href={`mailto:${SITE.email}`} data-testid="footer-mailto-link" className="flex gap-3 transition-colors hover:text-gold">
                <Mail className="mt-0.5 h-4 w-4 shrink-0 text-sage" />
                {SITE.email}
              </a>
            </li>
          </ul>
        </div>
      </div>

      <div className="border-t border-ivory/10">
        <div className="container-x flex flex-col items-center justify-between gap-2 py-6 text-xs text-ivory/45 sm:flex-row">
          <p data-testid="footer-copyright">© {new Date().getFullYear()} Vasudha Skin and Hair Clinic. All rights reserved.</p>
          <p>Muralinagar, Visakhapatnam</p>
        </div>
      </div>
    </footer>
  );
}
