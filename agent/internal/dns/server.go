package dns

import (
	"encoding/binary"
	"errors"
	"fmt"
	"io"
	"net"
	"strings"
	"sync"
	"time"

	"nebula-meshlight/agent/internal/api"
)

// Server is a minimal authoritative DNS server answering A queries for
// records supplied by the control plane.
type Server struct {
	listen  string
	records map[string]net.IP

	udp net.PacketConn
	tcp net.Listener
	wg  sync.WaitGroup
}

func normalizeName(name string) string {
	name = strings.ToLower(strings.TrimSpace(name))
	name = strings.TrimSuffix(name, ".")
	if name == "" {
		return "."
	}
	return name + "."
}

// NewServer prepares a DNS server; Start must be called to begin listening.
func NewServer(listen string, records []api.DNSRecord) (*Server, error) {
	if strings.TrimSpace(listen) == "" {
		return nil, errors.New("empty DNS listen address")
	}
	zone := make(map[string]net.IP, len(records))
	for _, record := range records {
		if record.Type != "" && !strings.EqualFold(record.Type, "A") {
			continue
		}
		ip := net.ParseIP(record.Value)
		if ip == nil {
			continue
		}
		ip4 := ip.To4()
		if ip4 == nil {
			continue
		}
		zone[normalizeName(record.FQDN)] = ip4
	}
	return &Server{listen: listen, records: zone}, nil
}

// Start binds UDP and TCP listeners on the configured address.
func (s *Server) Start() error {
	udp, err := net.ListenPacket("udp", s.listen)
	if err != nil {
		return fmt.Errorf("dns udp listen %s: %w", s.listen, err)
	}
	tcp, err := net.Listen("tcp", s.listen)
	if err != nil {
		_ = udp.Close()
		return fmt.Errorf("dns tcp listen %s: %w", s.listen, err)
	}
	s.udp = udp
	s.tcp = tcp
	s.wg.Add(2)
	go s.serveUDP()
	go s.serveTCP()
	return nil
}

// Stop closes listeners and waits for handlers to finish.
func (s *Server) Stop() {
	if s.udp != nil {
		_ = s.udp.Close()
	}
	if s.tcp != nil {
		_ = s.tcp.Close()
	}
	s.wg.Wait()
}

func (s *Server) serveUDP() {
	defer s.wg.Done()
	buf := make([]byte, 4096)
	for {
		n, addr, err := s.udp.ReadFrom(buf)
		if err != nil {
			return
		}
		query := append([]byte(nil), buf[:n]...)
		s.wg.Add(1)
		go func() {
			defer s.wg.Done()
			resp := s.response(query)
			if resp != nil {
				_, _ = s.udp.WriteTo(resp, addr)
			}
		}()
	}
}

func (s *Server) serveTCP() {
	defer s.wg.Done()
	for {
		conn, err := s.tcp.Accept()
		if err != nil {
			return
		}
		s.wg.Add(1)
		go func(c net.Conn) {
			defer s.wg.Done()
			defer c.Close()
			_ = c.SetDeadline(time.Now().Add(5 * time.Second))
			for {
				var lenBuf [2]byte
				if _, err := io.ReadFull(c, lenBuf[:]); err != nil {
					return
				}
				length := int(binary.BigEndian.Uint16(lenBuf[:]))
				if length <= 0 || length > 65535 {
					return
				}
				query := make([]byte, length)
				if _, err := io.ReadFull(c, query); err != nil {
					return
				}
				resp := s.response(query)
				if resp == nil {
					return
				}
				out := make([]byte, 2+len(resp))
				binary.BigEndian.PutUint16(out[:2], uint16(len(resp)))
				copy(out[2:], resp)
				if _, err := c.Write(out); err != nil {
					return
				}
			}
		}(conn)
	}
}

func readName(msg []byte, offset int) (string, int, error) {
	labels := make([]string, 0, 4)
	cursor := offset
	end := -1
	for jumps := 0; jumps < 16; jumps++ {
		if cursor >= len(msg) {
			return "", 0, errors.New("dns name truncated")
		}
		length := int(msg[cursor])
		if length == 0 {
			cursor++
			if end == -1 {
				end = cursor
			}
			name := strings.ToLower(strings.Join(labels, "."))
			if name == "" {
				return ".", end, nil
			}
			return name + ".", end, nil
		}
		if length&0xC0 == 0xC0 {
			if cursor+1 >= len(msg) {
				return "", 0, errors.New("dns pointer truncated")
			}
			pointer := int(binary.BigEndian.Uint16(msg[cursor:cursor+2]) & 0x3FFF)
			if end == -1 {
				end = cursor + 2
			}
			cursor = pointer
			continue
		}
		if length > 63 || cursor+1+length > len(msg) {
			return "", 0, errors.New("dns label invalid")
		}
		labels = append(labels, string(msg[cursor+1:cursor+1+length]))
		cursor += 1 + length
	}
	return "", 0, errors.New("dns compression loop")
}

func (s *Server) response(query []byte) []byte {
	if len(query) < 12 {
		return nil
	}
	flags := binary.BigEndian.Uint16(query[2:4])
	if flags&0x8000 != 0 {
		return nil
	}
	if binary.BigEndian.Uint16(query[4:6]) != 1 {
		return nil
	}
	name, qend, err := readName(query, 12)
	if err != nil || qend+4 > len(query) {
		return nil
	}
	qtype := binary.BigEndian.Uint16(query[qend : qend+2])
	qclass := binary.BigEndian.Uint16(query[qend+2 : qend+4])
	questionEnd := qend + 4

	respFlags := uint16(0x8400) | (flags & 0x0100) // QR, AA, copy RD
	var answer []byte
	answerCount := uint16(0)

	if qclass == 1 {
		if ip, ok := s.records[name]; ok {
			if qtype == 1 {
				answer = append(answer, 0xC0, 0x0C)
				answer = append(answer, 0x00, 0x01)             // TYPE A
				answer = append(answer, 0x00, 0x01)             // CLASS IN
				answer = append(answer, 0x00, 0x00, 0x00, 0x1E) // TTL 30
				answer = append(answer, 0x00, 0x04)
				answer = append(answer, ip.To4()...)
				answerCount = 1
			}
		} else {
			respFlags |= 3 // NXDOMAIN
		}
	}

	resp := make([]byte, 12)
	copy(resp[0:2], query[0:2])
	binary.BigEndian.PutUint16(resp[2:4], respFlags)
	binary.BigEndian.PutUint16(resp[4:6], 1)
	binary.BigEndian.PutUint16(resp[6:8], answerCount)
	resp = append(resp, query[12:questionEnd]...)
	resp = append(resp, answer...)
	return resp
}
