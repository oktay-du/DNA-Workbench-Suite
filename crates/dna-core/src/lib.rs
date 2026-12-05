//! Headless domain core. Phase B exposes read-only report metadata only.

mod report_meta;

pub use report_meta::{read_report_metadata, Fatal, Metadata};
