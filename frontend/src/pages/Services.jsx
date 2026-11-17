import { motion } from "framer-motion";
import { useAppointmentModal } from "@/components/AppointmentModal";
import Seo from "@/components/Seo";
import { Reveal, FadeIn, EASE } from "@/components/Reveal";
import ServiceCard from "@/components/ServiceCard";
import { useServices } from "@/lib/api";

export default function Services() {
  const { data: services = [], isLoading } = useServices();
  const { openModal } = useAppointmentModal();
  const spans = ["lg:col-span-7", "lg:col-span-5", "lg:col-span-5", "lg:col-span-7"];
  const spanFor = (i) => (i === services.length - 1 && services.length % 2 === 1 ? "lg:col-span-12" : spans[i % 4]);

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
            tailored to your skin. Choose a concern below and book a consultation to get started.
          </p>
        </FadeIn>
      </section>

      <section className="container-x pb-24 lg:pb-32">
        <div className="grid gap-7 sm:grid-cols-2 lg:grid-cols-12">
          {(isLoading ? Array.from({ length: 8 }) : services).map((s, i) =>
            isLoading ? (
              <div key={i} className={`h-96 animate-pulse rounded-3xl bg-sand/50 ${spans[i % 4]}`}>
                <div className="h-full w-full" />
              </div>
            ) : (
              <motion.div
                key={s.name}
                initial={{ opacity: 0, y: 28 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, amount: 0.15 }}
                transition={{ duration: 0.7, delay: 0.04 * (i % 2), ease: EASE }}
                className={spanFor(i)}
              >
                <ServiceCard service={s} index={i} />
              </motion.div>
            )
          )}
        </div>
        {!isLoading && services.length === 0 && (
          <p className="text-sm text-smoke" data-testid="services-empty-state">
            Service details are being updated. Please call the clinic to know more.
          </p>
        )}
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
