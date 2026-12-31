//! Prints the contract.
use std::{error::Error, io::Write};

fn main() -> Result<(), Box<dyn Error>> {
    let contract = billing::api().1.to_pretty_json()?;
    writeln!(std::io::stdout(), "{contract}")?;
    Ok(())
}
