import heroArtwork from "../assets/outside-in-insights-hero.png";

export function HeroBanner() {
  return (
    <figure
      className="hero-banner"
      aria-label="Outside-in Insights sunlit library scene with collaborative agents"
    >
      <span className="brass-tick brass-tick--tl" aria-hidden="true" />
      <span className="brass-tick brass-tick--tr" aria-hidden="true" />
      <span className="brass-tick brass-tick--bl" aria-hidden="true" />
      <span className="brass-tick brass-tick--br" aria-hidden="true" />

      <div className="hero-banner-frame">
        <img
          src={heroArtwork}
          alt="Sunlit botanical library where an owner collaborates with connected AI agents surrounded by orbital insight arcs"
          className="hero-banner-img"
          loading="eager"
          decoding="async"
        />

        <div className="hero-banner-veil" aria-hidden="true" />

        <svg
          className="hero-orbital-svg"
          viewBox="0 0 1200 180"
          preserveAspectRatio="none"
          aria-hidden="true"
        >
          {/* Subtle static architectural trajectories echoing the artwork's natural arcs */}
          <path
            className="hero-orbit-guide hero-orbit-guide--jade"
            d="M 70 112 C 330 -10, 870 -10, 1130 104"
            fill="none"
          />
          <path
            className="hero-orbit-guide hero-orbit-guide--brass"
            d="M 135 162 C 420 114, 780 114, 1065 156"
            fill="none"
          />

          {/* Whisper-quiet slow-gliding light filaments + leading motes */}
          <path
            className="hero-orbit-filament hero-orbit-filament--jade"
            d="M 70 112 C 330 -10, 870 -10, 1130 104"
            pathLength={1000}
            fill="none"
          />
          <path
            className="hero-orbit-mote hero-orbit-mote--jade"
            d="M 70 112 C 330 -10, 870 -10, 1130 104"
            pathLength={1000}
            fill="none"
          />

          <path
            className="hero-orbit-filament hero-orbit-filament--brass"
            d="M 135 162 C 420 114, 780 114, 1065 156"
            pathLength={1000}
            fill="none"
          />
          <path
            className="hero-orbit-mote hero-orbit-mote--brass"
            d="M 135 162 C 420 114, 780 114, 1065 156"
            pathLength={1000}
            fill="none"
          />
        </svg>
      </div>
    </figure>
  );
}
