import { useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowRight } from "lucide-react";
import { useAppointmentModal } from "@/components/AppointmentModal";
import Seo from "@/components/Seo";
import { Reveal, FadeIn } from "@/components/Reveal";
import { useServices } from "@/lib/api";
import { EXPERTISE_CATEGORIES } from "@/lib/siteConfig";

const TABS = [
  { key: "medical", label: "Medical Dermatology" },
  { key: "cosmetic", label: "Cosmetic Dermatology" },
  { key: "hair", label: "Hair & Scalp" },
];

export default function Services() {
  const { openModal } = useAppointmentModal();
  const [active, setActive] = useState("medical");

  const activeTab = TABS.find((t) => t.key === active);
  const items = EXPERTISE_CATEGORIES.find((c) => c.title === activeTab.label).items;

  return (
    <>
      <Seo
        title="Skin & Hair Treatments — Vasudha Skin & Hair Clinic"
        description="Explore dermatology treatments at Vasudha Skin and Hair Clinic, Visakhapatnam — acne care, hair-loss therapy, pigmentation treatment, chemical peels, PRP & GFC and more."
      />
      <section className="container-x pb-10 pt-28 lg:pt-36">
        <FadeIn>
          <p className="eyebrow">Our Services</p>
          <h1 className="mt-4 max-w-2xl font-serif text-5xl leading-[1.05] tracking-tighter text-ink sm:text-6xl">
            Care for every <span className="italic text-sage-dark">skin &amp; hair</span> concern.
          </h1>
          <p className="mt-6 max-w-xl text-base leading-relaxed text-smoke">
            Every treatment at Vasudha Skin and Hair Clinic begins with a proper consultation and a plan
            tailored to your skin. Pick a category below and enquire to get started.
          </p>
        </FadeIn>
      </section>

      <section className="container-x pb-24 lg:pb-32">
        <div className="flex flex-wrap gap-3" role="tablist" aria-label="Treatment categories">
          {TABS.map((tab) => (
            <button
              key={tab.key}
              type="button"
              role="tab"
              aria-selected={active === tab.key}
              onClick={() => setActive(tab.key)}
              data-testid={`treatment-tab-${tab.key}`}
              className={`rounded-full px-6 py-3 text-sm font-semibold transition-colors duration-300 ${
                active === tab.key
                  ? "bg-sage-dark text-white shadow-md"
                  : "border border-sand bg-white text-ink hover:border-sage"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        <AnimatePresence mode="wait">
          <motion.div
            key={active}
            initial={{ opacity: 0, y: 14 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -8 }}
            transition={{ duration: 0.25 }}
            className="mt-10 grid gap-7 sm:grid-cols-2 lg:grid-cols-3"
          >
            {items.map((t, i) => (
              <div
                key={t.name}
                className="group flex h-full flex-col overflow-hidden rounded-2xl border border-sand bg-white transition-[transform,box-shadow] duration-300 hover:-translate-y-1 hover:shadow-lg hover:shadow-ink/5"
                data-testid={`treatment-card-${i}`}
              >
                <div className="relative h-44 overflow-hidden">
                  <img
                    src={t.img}
                    alt={t.name}
                    loading="lazy"
                    className="h-full w-full object-cover transition-transform duration-500 group-hover:scale-105"
                  />
                  <span className="absolute right-4 top-4 rounded-full bg-white/90 px-3 py-1 font-serif text-sm italic text-ink/80 backdrop-blur-sm">
                    {String(i + 1).padStart(2, "0")}
                  </span>
                </div>
                <div className="flex flex-1 flex-col p-6">
                  <h3 className="font-serif text-xl leading-snug text-ink">{t.name}</h3>
                  <p className="mt-2.5 flex-1 text-sm leading-relaxed text-smoke">{t.desc}</p>
                  <button
                    type="button"
                    onClick={() => openModal(t.name)}
                    data-testid={`treatment-enquire-${i}`}
                    className="mt-5 inline-flex items-center gap-2 self-start text-sm font-semibold text-coral transition-colors duration-200 hover:text-coral-dark"
                  >
                    Enquire <ArrowRight className="h-4 w-4 transition-transform duration-300 group-hover:translate-x-1" />
                  </button>
                </div>
              </div>
            ))}
          </motion.div>
        </AnimatePresence>

        <Reveal>
          <div className="mt-16 rounded-[2.5rem] bg-sage-soft px-8 py-12 text-center sm:px-12">
            <h2 className="mx-auto max-w-xl font-serif text-3xl leading-tight tracking-tight text-ink sm:text-4xl">
              Not sure which treatment you need?
            </h2>
            <p className="mx-auto mt-3 max-w-md text-sm leading-relaxed text-smoke">
              Book a consultation with Dr. Vasudha Varada — she will examine your skin or hair concern and
              recommend the right course of treatment.
            </p>
            <button type="button" onClick={() => openModal()} data-testid="services-book-consultation-button" className="btn-primary btn-glow mt-8">
              Book a Consultation
            </button>
          </div>
        </Reveal>
      </section>
    </>
  );
}
