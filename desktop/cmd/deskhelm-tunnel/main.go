// deskhelm-tunnel holds one gateway tunnel for the connection service. It
// reads its configuration, which has a private key, as one JSON line on stdin
// and ends when stdin closes. It prints "ready", or the reason it ended.
package main

import (
	"bufio"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"os"

	"github.com/cuihuir/deskhelm/desktop/internal/tunnel"
)

func main() {
	reader := bufio.NewReaderSize(os.Stdin, 16*1024)
	line, err := reader.ReadSlice('\n')
	var config tunnel.Config
	if err != nil || json.Unmarshal(line, &config) != nil {
		fmt.Println("invalid")
		os.Exit(2)
	}
	ctx, cancel := context.WithCancel(context.Background())
	go func() {
		_, _ = io.Copy(io.Discard, reader)
		cancel()
	}()
	err = tunnel.Run(ctx, config, func() { fmt.Println("ready") })
	if ctx.Err() != nil {
		return
	}
	fmt.Println(err)
	os.Exit(1)
}
