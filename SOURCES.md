# BioCloud research notes and scenario assumptions

Preserved from the public pages before the visual cleanup. These are the original source notes, not an independent verification. All post-2026 events and performance figures are invented for the Compass case; the write-cost extrapolation is not measured total cost of ownership.

## site/index.html

- **r1:** AWS Snowmobile: a 45-foot shipping container on a semi-truck that carried up to 100 PB. Launched 2016, retired 2024.
- **r2:** Erlich & Zielinski, "DNA Fountain enables a robust and efficient storage architecture," *Science* (2017): 215 PB per gram of DNA.
- **r3:** International Energy Agency, *Energy and AI* (2025): data-centre electricity demand projected to more than double by 2030.
- **r4:** Grass et al., "Robust chemical preservation of digital information on DNA in silica with error-correcting codes," *Angewandte Chemie* (2015).
- **r5:** University of Washington News, "UW team stores digital images in DNA — and retrieves them perfectly," April 2016. Photo: Tara Brown Photography / University of Washington, used with credit for a non-commercial case study.
- **r6:** IDC, Global DataSphere and Global StorageSphere, November 2026: about 274 ZB of data generated in 2026, against about 13 ZB of installed storage capacity worldwide.
- **r7:** CBRE, North America Data Center Trends H2 2025 (February 2026): primary-market vacancy at a record low of 1.4%; grid capacity for existing projects largely booked through 2030.
- **r8:** Seagate and Western Digital earnings calls, early 2026, reported by Tom's Hardware and The Register: nearline hard-drive output for 2026 fully allocated; TrendForce puts lead times at over 52 weeks.

## site/about.html

- **s1:** Erlich & Zielinski, DNA Fountain enables a robust and efficient storage architecture, Science, 2017.
- **s2:** El-Shaikh, Seeger & Heinis, [An Economic Analysis of DNA-based Data Storage Systems](https://arxiv.org/abs/2608.26342), arXiv preprint, 2026. The study estimates an eight-to-nine-order-of-magnitude cost gap with archival storage; continuation of existing trends alone does not close it.
- **s3:** International Energy Agency, Energy and AI, 2025: global data-centre electricity demand projected to more than double by 2030.
- **s4:** Kjær et al., A 2-million-year-old ecosystem in Greenland uncovered by environmental DNA, Nature, 2022.
- **s5:** IBM Support, LTO-10 drives are not backward compatible; The Register, LTO tape shipments 2024–2025.
- **s6:** IDC, Global DataSphere and Global StorageSphere, November 2026.
- **s8:** Nguyen et al., Scaling DNA data storage with nanoscale electrode wells, Science Advances, 2021. See also [Massively parallel homogeneous amplification of chip-scale DNA for DNA information storage](https://www.nature.com/articles/s41467-025-55986-9), Nature Communications, 2025.
- **s9:** [DNA storage: research landscape and future prospects](https://doi.org/10.1093/nsr/nwaa007), National Science Review, 2020. Historical write-cost estimate: $800M/TB, at $0.0001/base and one bit/base, not a verified 2026 vendor quote.
- **s10:** Fictional 2035 cost model: assume two successive 1,000-fold reductions in the historical write-cost benchmark through new manufacturing architectures (by 2029) and chemistry/process improvements (by 2032), followed by 12 cumulative production doublings from a pilot-scale base at a 30% assumed learning rate. $800,000,000 ÷ 1,000 ÷ 1,000 × 0.7^12 = $11.07/TB. The separate 100-fold read-cost reduction is an illustrative assumption. These are aggressive counterfactuals, not measured learning rates, and the write figure excludes system integration, redundancy, reads and operations. Actual competitiveness depends on all of those costs and workload-level throughput and latency.

## Scale comparison — image credits and methodology

- Truck photo: Sergei Skrynnik / Pexels (photo 11053643).
- DNA photo: Tara Brown Photography / University of Washington (see r5).
- The truck is the same 45-ft size as AWS Snowmobile (2016–2024), not Snowmobile itself. DNA weight uses the 215 PB per gram demonstrated in 2017. This compares storage media, not complete systems: readers, writers, packaging, redundancy and facility overhead are excluded.

## Revised scale comparison photography

- Truck: [Robert So / Pexels](https://www.pexels.com/photo/white-volvo-vnl-300-heavy-duty-truck-18468424/), free stock photo. Illustrative truck, not an AWS Snowmobile.
- Vial: [Laura Beauty Designer / Pexels](https://www.pexels.com/photo/close-up-of-gloved-hand-holding-a-small-medicine-vial-31870728/), free stock photo. The vial is an illustrative scale reference, not a verified DNA sample or an exabyte storage device.
- The approximately 5 g figure is based on the 215 PB/g research density, excluding hardware, packaging and system overhead.

## Current comparison imagery — visual references

- Aerial truck: [Oaklins, Via Mobilis](https://www.oaklins.com/fr/en/deals/110563/). Full trailer visible; not an AWS Snowmobile.
- DNA tube: [IEEE Spectrum, Tech Companies Mull Storing Data in DNA](https://spectrum.ieee.org/tech-companies-mull-storing-data-in-dna), photo credited by IEEE to Getty Images. The sample is illustrative, not a verified one-exabyte sample.
- Both are externally hosted reference images. Exact match to earlier selected previews and reuse rights have not been verified; review permissions before using them beyond this case-study preview.

## Homepage capital expenditure model

- Default fictional 2035 inputs: 10 storage-dedicated conventional facilities, 10× effective system-level storage density, $200 million footprint-related construction cost per conventional facility. The $200M figure is an adjustable scenario input, not a market average. A 10× system-level ratio is an engineering hypothesis, not measured BioCloud performance; it assumes all auxiliary equipment and redundancy are included in the ratio.
- Equal usable storage capacity (not compute): molecular facility-equivalent footprint = facility count / density multiplier; conventional construction = count × cost; molecular construction = count × cost / density; gross avoided construction = count × cost × (1 − 1/density). Default: $2B − $200M = $1.8B, 90% smaller footprint. Fractional facilities are equivalent footprints, not a count of physical buildings.
- Assumes construction cost scales linearly with footprint. Excludes land, equipment, molecular writers/readers, integration, operations and financing; gross construction savings are not net CAPEX or an established customer quote. Conventional storage improvements and workload performance also require validation.
- Removed the homepage 274 ZB annual data generation versus 13 ZB installed capacity graphic: a flow and a stock cannot establish a storage shortfall. Historical estimates retained above for reference only.

## Revised CAPEX model — two buyer inputs (supersedes initial model above)

- User controls number of equal-size storage-dedicated conventional facilities (1–100, default 9) and IT load per facility (20, 60, 100, 250, 500 or 1,000 MW; default 100 MW). MW is power, not storage capacity; size choices are illustrative project scales, not formal industry classifications.
- Fixed conventional construction benchmark: [Turner & Townsend, Data centre construction cost index 2026–27](https://www.turnerandtownsend.com/insights/data-centre-construction-cost-index-2026-27/), US average $12.08/W = $12.08M/MW for a typical 60 MW design. General data centre benchmark, not a dedicated HDD facility quote; larger capacities use linear extrapolation in constant 2026 dollars.
- Fixed projected system-level density 10×; not an empirical BioCloud result. Equal usable storage capacity is assumed. Conventional construction = n × MW × $12.08M; illustrative molecular construction = conventional × 0.1; gross avoided construction = conventional × 0.9. Default: $10.872B − $1.0872B = $9.7848B. Maximum model scenario: 100 × 1,000 MW, $1,208B conventional, $1,087.2B gross avoided (hypothetical, not an observed investment program). The assumption that construction costs scale with floor area is unvalidated, and density does not imply power reduction or net capital savings. Excludes land, active IT equipment, integration and operations.

## Condensed About page

The five-block institutional About preserves the existing fictional November 2034 founding, January 2035 $20M seed, September 2035 launch, integrated molecular storage architecture and caching. Detailed speculative cost trajectory, engineering assumptions and background research remain documented above rather than repeated on the public About. Founder photo intentionally blank; fictional leadership roster removed.
