output "courier_queue_url" {
  value = aws_sqs_queue.courier.url
}

output "courier_queue_arn" {
  value = aws_sqs_queue.courier.arn
}

output "courier_dlq_url" {
  value = aws_sqs_queue.courier_dlq.url
}

output "courier_dlq_arn" {
  value = aws_sqs_queue.courier_dlq.arn
}

output "events_queue_url" {
  value = aws_sqs_queue.events.url
}

output "events_queue_arn" {
  value = aws_sqs_queue.events.arn
}

output "events_dlq_url" {
  value = aws_sqs_queue.events_dlq.url
}

output "events_dlq_arn" {
  value = aws_sqs_queue.events_dlq.arn
}
