# ADR 0019: Separate Load and Store D-Cache Request Ports

> **Status:** Accepted
> **Date:** 2026-07-05
> **Related:** [LSQ_Block_Spec.md §1.5](../../../docs/block_spec_cl/LSQ_Block_Spec.md), [params.py](../../../pymtl3/o3/params.py)

## Context

The LSQ issues PA-based D-Cache requests (dcache_pa_req) for two purposes: (1) load fills — when a speculative L1 probe (va_probe) misses, the LSQ sends a PA-based load request that can refill the L1; (2) store writebacks — when a store commits, the LSQ sends a PA-based store write to the D-Cache.

These two request types have different bandwidth requirements and timing characteristics:
- Load fills are on the critical path (a missed load is stalled until the fill completes)
- Store writebacks are at commit (lower bandwidth, TSO-serialized — one store in flight at a time)

## Decision

**Separate load_pa_req and store_pa_req ports.**

- `load_pa_req`: `LoadPorts` ports (default 4) for load fills after va_probe miss
- `store_pa_req`: `StorePorts` ports (default 2) for store writebacks at commit

Dedicated ports prevent head-of-line blocking: a burst of store writebacks cannot block a critical load fill. The port counts match the existing `LoadPorts`/`StorePorts` parameters in params.py.

The va_probe interface (speculative L1 probe) shares the same port count as DTLB (`DTLBPorts`) since va_probe and DTLB are issued in parallel — every DTLB translation has a matching va_probe.

## Alternatives Considered

### Unified pa_req ports

A single pool of pa_req ports shared by loads and stores. Simpler interface but a burst of store writebacks could fill the port pool and delay critical load fills.

**Rejected because:** head-of-line blocking risk on the load fill critical path.

### Unified va_probe + pa_req

A single D-Cache interface with a `is_speculative` flag. The D-Cache distinguishes speculative probes from normal requests.

**Rejected in ADR 0015:** two separate interfaces (va_probe + pa_req) are cleaner for the VIPT flow.

## Consequences

- LSQ has three D-Cache interface groups: `dcache_va_probe` (DTLBPorts ports), `dcache_load_pa_req` (LoadPorts ports), `dcache_store_pa_req` (StorePorts ports)
- Load fills use `load_pa_req` ports; store writebacks use `store_pa_req` ports
- No arbitration between loads and stores for pa_req ports
- params.py `LoadPorts` and `StorePorts` control the port counts
