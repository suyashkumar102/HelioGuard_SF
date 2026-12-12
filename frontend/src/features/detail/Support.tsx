export default function Support() {
  return (
    <div className="source-guide">
      <article>
        <h2>What counts as a flare?</h2>
        <p>The forecast asks whether a new M1.0 or stronger flare begins after issue and within the next 24 hours. M1.0 corresponds to a peak 1–8 Å flux of 10⁻⁵ W/m². A flare already underway at issue does not count as a new onset.</p>
        <a href="/replay">Explore a real forecast →</a>
      </article>
      <article>
        <h2>What was known at issue?</h2>
        <p>We reconstruct arrival four minutes after each GOES-18 one-minute measurement closes. Scoring waits for the forecast window and both archived daily event reports. These archive times are assumptions. The live monitor records actual receipt times.</p>
        <a href="https://data.ngdc.noaa.gov/platforms/solar-space-observing-satellites/goes/goes18/l2/data/xrsf-l2-avg1m/">NOAA X-ray flux archive</a> · <a href="https://www.spaceweather.gov/products/solar-and-geophysical-event-reports">SWPC event reports</a>
      </article>
      <article>
        <h2>Why compare with persistence?</h2>
        <p>Solar activity clusters. The baseline checks whether flux reached M level over the previous 24 hours, then uses the corresponding smoothed event rate learned in training. HelioGuard uses flux history and sigmoid calibration. Brier score is the mean squared error of the probabilities.</p>
        <a href="/verification">Compare scores and reliability →</a>
      </article>
      <article>
        <h2>What remains uncertain?</h2>
        <p>The August–December 2025 development audit uses overlapping hourly forecasts. In the 72-hour quiet study, the model missed all four eligible first onsets. Selected examples illustrate the method. They cannot establish live performance.</p>
        <p>The next test will compare changes in background flux with persistence across more quiet periods, counting missed onsets and false alarms together.</p>
        <p>Cesium shows which regions were sunlit. It cannot predict outage locations or severity.</p>
        <a href="https://www.spaceweather.gov/impacts/hf-radio-communications">NOAA on HF radio</a> · <a href="https://github.com/suyashkumar102/helioguard-temp/blob/main/docs/PHASE3_RESULTS.md">Study report and protocol</a>
      </article>
    </div>
  );
}
