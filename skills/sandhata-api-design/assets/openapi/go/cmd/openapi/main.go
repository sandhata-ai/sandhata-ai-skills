// Command openapi prints the contract.
package main

import (
	"encoding/json"
	"log"
	"os"

	api "example.com/billing"
)

func main() {
	_, description := api.New()
	out := json.NewEncoder(os.Stdout)
	out.SetIndent("", "  ")
	if err := out.Encode(description.OpenAPI()); err != nil {
		log.Fatal(err)
	}
}
