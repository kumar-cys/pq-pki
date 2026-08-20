# Dilithium Key Generation Workflow (Mermaid)

```mermaid
graph TD
    A[Parameter Initialization<br/><i>Dilithium2, 3, or 5</i>] --> B[Seed Generation & Matrix Expansion<br/><i>Generate seeds &rho;, &rho;', &zeta; via CSPRNG</i>]
    B --> C[Secret Vector Sampling (s1, s2)<br/><i>Sample error vectors</i>]
    C --> D[NTT Transformation<br/><i>Transform A and s1 to frequency domain</i>]
    D --> E[Key Pair Construction (PK & SK)<br/><i>Compute t = As1 + s2 and Compress</i>]
    E --> F[Verification<br/><i>Sign/Verify check</i>]

    subgraph Optimizations
        O1[Precompute NTT Constants<br/>AVX2 Vectorization]
        O2[Efficient SHAKE-128/256<br/>In-place Matrix Expansion]
        O3[Loop Unrolling<br/>Memory-Efficient Packing]
    end

    A -.-> O1
    B -.-> O2
    E -.-> O3
```
