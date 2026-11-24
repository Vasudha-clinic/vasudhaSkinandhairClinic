import { GraduationCap, Briefcase, ScrollText, Award, ArrowRight, Stethoscope, Sparkles, Scissors } from "lucide-react";
import { useAppointmentModal } from "@/components/AppointmentModal";
import Seo from "@/components/Seo";
import { Reveal, FadeIn } from "@/components/Reveal";
import { DOCTOR } from "@/lib/siteConfig";

const EDUCATION = [
  { degree: "M.B.B.S.", place: "Andhra Medical College, Visakhapatnam", year: "2013" },
  { degree: "M.D. (Dermatology)", place: "Rangaraya Government Medical College, Kakinada", year: "2017" },
];

const EXPERIENCE = [
  { role: "Consultant Dermatologist", place: "Twacha Skin and Hair Clinic, Kochi", period: "Jul 2024 – May 2025" },
  { role: "Consultant Dermatologist", place: "Idha Skin Clinic, Bengaluru", period: "Feb 2022 – Apr 2024" },
  { role: "Senior Resident", place: "Siddhartha Government Medical College, Vijayawada", period: "Aug 2017 – Jul 2018" },
];

const EXPERTISE = [
  "Clinical dermatology",
  "Cosmetic dermatology",
  "Procedural dermatology",
  "PRP therapy",
  "Chemical peels",
  "Botox",
  "Dermatosurgery & biopsies",
];

const ACHIEVEMENTS = [
  "Appreciation certificate at a state-level quiz competition, ASRAM College, Eluru.",
  "Oral paper presentation on childhood leprosy at the Andhra Pradesh State Dermatology Conference.",
  "Poster presentation at Dermacon 2015, Mangalore.",
  "Publication: Vukkadala ND, Kishore JCKLP, Varada V. Clinical, bacteriological and histopathological profile of childhood leprosy. J. Evolution Med. Dent. Sci. 2017;6(24):2042–2045.",
];

const EXPERTISE_CATEGORIES = [
  {
    icon: Stethoscope,
    title: "Medical Dermatology",
    items: [
      { name: "Acne & Rosacea Care", desc: "Medical treatment for active acne, breakouts and facial redness to calm and clear your skin." },
      { name: "Eczema & Allergy Management", desc: "Lasting relief for eczema, rashes and skin allergies with care plans made for your skin." },
      { name: "Vitiligo & Pigment Disorders", desc: "Careful diagnosis and treatment for vitiligo and uneven skin pigmentation." },
      { name: "Mole & Skin Screening", desc: "Full-body mole checks and early skin-cancer screening for complete peace of mind." },
      { name: "Nail & Fungal Disorders", desc: "Treatment for nail fungus, infections and nail changes caused by skin conditions." },
      { name: "Pediatric Dermatology", desc: "Gentle, child-friendly care for common baby and childhood skin concerns." },
    ],
  },
  {
    icon: Sparkles,
    title: "Cosmetic Dermatology",
    items: [
      { name: "Anti-Wrinkle Injectables", desc: "Safe injectables that soften fine lines and wrinkles for a naturally rested look." },
      { name: "Medical-Grade Peels", desc: "Professional peels that brighten dull skin, fade marks and smooth rough texture." },
      { name: "Microneedling", desc: "Collagen-boosting micro-treatment that improves skin texture, scars and open pores." },
      { name: "HydraFacial & Medi-Facials", desc: "Deep-cleansing, hydrating facials for an instant healthy glow with no downtime." },
    ],
  },
  {
    icon: Scissors,
    title: "Hair & Scalp",
    items: [
      { name: "Hair Loss Consultation", desc: "A thorough diagnosis of your hair loss to find the cause before treating it." },
      { name: "PRP Hair Therapy", desc: "Growth-factor therapy using your own blood to strengthen and regrow thinning hair." },
      { name: "Alopecia Areata Care", desc: "Medical care for patchy hair loss that calms the immune attack and supports regrowth." },
      { name: "Scalp Disorders", desc: "Effective treatment for dandruff, psoriasis, itching and other stubborn scalp conditions." },
    ],
  },
];

export default function About() {
  const { openModal } = useAppointmentModal();
  return (
    <>
      <Seo
        title="About Dr. Vasudha Varada — Vasudha Skin & Hair Clinic"
        description="Meet Dr. Vasudha Varada, M.B.B.S., M.D. (Dermatology) — Consultant Dermatologist & Cosmetologist at Vasudha Skin and Hair Clinic, Visakhapatnam."
      />
      <section className="container-x pb-10 pt-28 lg:pt-36">
        <FadeIn>
          <p className="eyebrow">About</p>
          <h1 className="mt-4 max-w-2xl font-serif text-5xl leading-[1.05] tracking-tighter text-ink sm:text-6xl">
            Meet <span className="italic text-coral">Dr. Vasudha Varada</span>
          </h1>
        </FadeIn>
      </section>

      <section className="container-x pb-20 lg:pb-28">
        <div className="grid gap-14 lg:grid-cols-12">
          <div className="lg:col-span-5">
            <Reveal>
              <div className="relative mx-auto max-w-sm">
                <div aria-hidden className="absolute -inset-3 rounded-b-[2.5rem] rounded-t-[10rem] border border-gold/50" />
                <div className="relative aspect-[4/5] overflow-hidden rounded-b-[2.5rem] rounded-t-[10rem] bg-sand/40">
                  <img
                    src={DOCTOR.photo}
                    alt={`${DOCTOR.name}, ${DOCTOR.degrees} — Consultant Dermatologist`}
                    className="h-full w-full object-cover"
                  />
                </div>
              </div>
              <div className="mx-auto mt-8 max-w-sm rounded-3xl border border-sand bg-white p-6" data-testid="about-doctor-card">
                <p className="font-serif text-2xl text-ink">{DOCTOR.name}</p>
                <p className="mt-1 text-sm text-smoke">{DOCTOR.degrees}</p>
                <p className="text-sm text-smoke">{DOCTOR.designation}</p>
                <p className="mt-3 inline-block rounded-full bg-sage-soft px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.14em] text-sage-dark">
                  Regd. No. {DOCTOR.regdNo}
                </p>
              </div>
            </Reveal>
          </div>

          <div className="lg:col-span-7">
            <Reveal>
              <h2 className="font-serif text-3xl leading-tight tracking-tight text-ink sm:text-4xl">
                A dermatologist devoted to honest, effective care.
              </h2>
              <div className="mt-6 space-y-5 text-base leading-relaxed text-smoke">
                <p>
                  Dr. Vasudha Varada is a Consultant Dermatologist and Cosmetologist practising at Vasudha
                  Skin and Hair Clinic, Visakhapatnam. She completed her M.B.B.S. at Andhra Medical College,
                  Visakhapatnam, and her M.D. in Dermatology at Rangaraya Government Medical College, Kakinada.
                </p>
                <p>
                  Over her clinical career she has served as a Consultant Dermatologist at Twacha Skin and
                  Hair Clinic in Kochi and Idha Skin Clinic in Bengaluru, and began her postgraduate career as
                  a Senior Resident at Siddhartha Government Medical College, Vijayawada.
                </p>
                <p>
                  Her practice spans clinical and cosmetic dermatology — diagnosing and treating a wide range
                  of skin, hair and nail conditions, and performing procedures such as PRP therapy, chemical
                  peels, botox and minor dermatosurgery. She believes in thorough skin
                  examinations, accurate diagnosis and treatment plans that are tailored to each patient.
                </p>
              </div>
            </Reveal>
            <Reveal delay={0.1}>
              <div className="mt-8">
                <p className="text-xs font-semibold uppercase tracking-[0.22em] text-gold-dark">Special Interests &amp; Expertise</p>
                <div className="mt-4 flex flex-wrap gap-2.5">
                  {EXPERTISE.map((e) => (
                    <span key={e} className="rounded-full border border-sand bg-white px-4 py-2 text-xs font-semibold text-ink">
                      {e}
                    </span>
                  ))}
                </div>
              </div>
            </Reveal>
          </div>
        </div>
      </section>

      <section className="bg-white py-20 lg:py-28">
        <div className="container-x grid gap-8 lg:grid-cols-3">
          <Reveal>
            <div className="h-full rounded-3xl border border-sand p-8" data-testid="about-education-card">
              <span className="inline-flex h-12 w-12 items-center justify-center rounded-2xl bg-sage-soft text-sage-dark">
                <GraduationCap className="h-5 w-5" />
              </span>
              <h3 className="mt-5 font-serif text-2xl text-ink">Education</h3>
              <ul className="mt-5 space-y-5">
                {EDUCATION.map((e) => (
                  <li key={e.degree}>
                    <p className="text-sm font-semibold text-ink">{e.degree}</p>
                    <p className="text-sm text-smoke">{e.place}</p>
                    <p className="text-xs font-semibold uppercase tracking-[0.14em] text-gold-dark">{e.year}</p>
                  </li>
                ))}
              </ul>
            </div>
          </Reveal>
          <Reveal delay={0.08}>
            <div className="h-full rounded-3xl border border-sand p-8" data-testid="about-experience-card">
              <span className="inline-flex h-12 w-12 items-center justify-center rounded-2xl bg-sage-soft text-sage-dark">
                <Briefcase className="h-5 w-5" />
              </span>
              <h3 className="mt-5 font-serif text-2xl text-ink">Experience</h3>
              <ul className="mt-5 space-y-5">
                {EXPERIENCE.map((x) => (
                  <li key={x.place} className="relative border-l border-sand pl-4">
                    <p className="text-sm font-semibold text-ink">{x.role}</p>
                    <p className="text-sm text-smoke">{x.place}</p>
                    <p className="text-xs font-semibold uppercase tracking-[0.14em] text-gold-dark">{x.period}</p>
                  </li>
                ))}
              </ul>
            </div>
          </Reveal>
          <Reveal delay={0.16}>
            <div className="h-full rounded-3xl border border-sand p-8" data-testid="about-achievements-card">
              <span className="inline-flex h-12 w-12 items-center justify-center rounded-2xl bg-sage-soft text-sage-dark">
                <ScrollText className="h-5 w-5" />
              </span>
              <h3 className="mt-5 font-serif text-2xl text-ink">Achievements &amp; Publications</h3>
              <ul className="mt-5 space-y-4">
                {ACHIEVEMENTS.map((a, i) => (
                  <li key={i} className="flex items-start gap-3 text-sm leading-relaxed text-smoke">
                    <Award className="mt-0.5 h-4 w-4 shrink-0 text-gold-dark" />
                    {a}
                  </li>
                ))}
              </ul>
            </div>
          </Reveal>
        </div>
        <div className="container-x mt-14 text-center">
          <Reveal>
            <p className="mx-auto max-w-xl font-serif text-2xl italic leading-snug text-ink sm:text-3xl">
              "Every skin is different. My approach is simple — listen first, diagnose carefully, and treat
              with what actually works."
            </p>
            <p className="mt-4 text-xs font-semibold uppercase tracking-[0.2em] text-smoke">— {DOCTOR.name}</p>
            <button type="button" onClick={() => openModal()} data-testid="about-book-button" className="btn-primary btn-glow mt-9">
              Book a Consultation <ArrowRight className="h-4 w-4" />
            </button>
          </Reveal>
        </div>
      </section>

      <section className="container-x pb-20 lg:pb-28">
        <Reveal>
          <p className="eyebrow">Specialized Dermatology Treatments</p>
          <h2 className="mt-4 max-w-2xl font-serif text-4xl leading-tight tracking-tight text-ink sm:text-5xl">
            Our Areas of Expertise.
          </h2>
        </Reveal>
        <div className="mt-12 grid gap-7 sm:grid-cols-2 lg:grid-cols-3">
          {EXPERTISE_CATEGORIES.map((cat, i) => (
            <Reveal key={cat.title} delay={0.06 * i}>
              <div
                className="h-full rounded-3xl border border-sand bg-white p-8 transition-[transform,box-shadow] duration-300 hover:-translate-y-1 hover:shadow-lg hover:shadow-ink/5"
                data-testid={`expertise-card-${i}`}
              >
                <span className="inline-flex h-12 w-12 items-center justify-center rounded-2xl bg-sage-soft text-sage-dark">
                  <cat.icon className="h-5 w-5" />
                </span>
                <h3 className="mt-5 font-serif text-2xl text-ink">{cat.title}</h3>
                <ul className="mt-5 space-y-3.5">
                  {cat.items.map((item) => (
                    <li key={item.name} className="flex items-start gap-3">
                      <span className="mt-1.5 inline-block h-1.5 w-1.5 shrink-0 rounded-full bg-gold" />
                      <div>
                        <p className="text-sm font-semibold leading-snug text-ink">{item.name}</p>
                        <p className="mt-0.5 text-xs leading-relaxed text-smoke">{item.desc}</p>
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            </Reveal>
          ))}
        </div>
      </section>
    </>
  );
}
